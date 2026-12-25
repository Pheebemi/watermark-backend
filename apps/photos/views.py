import io
import logging
import os
import uuid
import zipfile
from datetime import timedelta

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.http import HttpResponse
from django.utils import timezone
from django.utils.http import content_disposition_header
from django.views.generic import TemplateView
from PIL import UnidentifiedImageError
from rest_framework.permissions import AllowAny, IsAdminUser
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Photo
from .serializers import PhotoSerializer
from .utils import add_church_watermark

logger = logging.getLogger(__name__)

MAX_FILES = 30


class HomeView(TemplateView):
    template_name = 'photos/index.html'
    extra_context = {'max_files': MAX_FILES, 'keep_minutes': settings.PHOTO_RETENTION_MINUTES}

    def get(self, request, *args, **kwargs):
        response = super().get(request, *args, **kwargs)
        # The page is the same for everyone, so Vercel's CDN can serve it.
        # Vercel clears this cache on every deployment.
        response['Cache-Control'] = 'public, max-age=0, s-maxage=86400'
        return response


def cleanup_old_photos():
    cutoff = timezone.now() - timedelta(minutes=settings.PHOTO_RETENTION_MINUTES)
    old = list(Photo.objects.filter(created_at__lt=cutoff))
    if not old:
        return
    names = [field.name for photo in old for field in (photo.image, photo.watermarked) if field]
    try:
        delete_files(names)
    except Exception:
        # Keep the rows so the next upload tries again.
        logger.exception('Could not delete old photo files')
        return
    Photo.objects.filter(pk__in=[photo.pk for photo in old]).delete()


def delete_files(names):
    if hasattr(default_storage, 'delete_many'):
        default_storage.delete_many(names)
    else:
        for name in names:
            default_storage.delete(name)


def jpeg_name(photo):
    stem = os.path.splitext(photo.original_name)[0] or f'photo-{photo.id}'
    return f'{stem}.jpg'


class PhotoListView(APIView):
    permission_classes = [IsAdminUser]

    def get(self, request):
        photos = Photo.objects.all().order_by('-created_at')
        serializer = PhotoSerializer(photos, many=True, context={'request': request})
        return Response({"success": True, "data": serializer.data})


class PhotoDetailView(APIView):
    permission_classes = [IsAdminUser]

    def get(self, request, pk):
        try:
            photo = Photo.objects.get(pk=pk)
        except Photo.DoesNotExist:
            return Response({"success": False, "error": "Photo not found"}, status=404)
        serializer = PhotoSerializer(photo, context={'request': request})
        return Response({"success": True, "data": serializer.data})


class PhotoUploadView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        cleanup_old_photos()

        files = request.FILES.getlist('images')

        if not files:
            return Response({"success": False, "error": "No files provided"}, status=400)

        if len(files) > MAX_FILES:
            return Response({"success": False, "error": f"Maximum {MAX_FILES} images per upload"}, status=400)

        results = []
        errors = []

        for file in files:
            try:
                stamped = add_church_watermark(file, settings.CHURCH_LOGO_PATH)
                photo = Photo(original_name=os.path.basename(file.name)[:255])
                # Random name: the file URL is public, so it must not be guessable.
                photo.watermarked.save(f'{uuid.uuid4().hex}.jpg', ContentFile(stamped))

                results.append({
                    "id": photo.id,
                    "original_name": photo.original_name,
                    "watermarked_url": request.build_absolute_uri(photo.watermarked.url)
                })

            except UnidentifiedImageError:
                errors.append({"file": file.name, "error": "This file isn't a photo we can read. Try a JPG or PNG."})
            except Exception:
                logger.exception('Could not watermark %s', file.name)
                errors.append({"file": file.name, "error": "Something went wrong with this photo. Try again."})

        return Response({
            "success": True,
            "data": {"processed": results, "errors": errors, "total": len(results)}
        })


class PhotoDownloadSingleView(APIView):
    permission_classes = [IsAdminUser]

    def get(self, request, pk):
        try:
            photo = Photo.objects.get(pk=pk)
        except Photo.DoesNotExist:
            return Response({"success": False, "error": "Photo not found"}, status=404)

        try:
            with photo.watermarked.open('rb') as f:
                content = f.read()
        except (ValueError, FileNotFoundError):
            return Response({"success": False, "error": "Watermarked file not found"}, status=404)

        return HttpResponse(content, headers={
            'Content-Type': 'image/jpeg',
            'Content-Disposition': content_disposition_header(True, jpeg_name(photo)),
        })


class PhotoDownloadZipView(APIView):
    permission_classes = [IsAdminUser]

    def post(self, request):
        photo_ids = request.data.get('ids', [])

        if not photo_ids:
            return Response({"success": False, "error": "No photo IDs provided"}, status=400)

        photos = Photo.objects.filter(id__in=photo_ids)

        zip_buffer = io.BytesIO()
        with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as zip_file:
            for photo in photos:
                try:
                    with photo.watermarked.open('rb') as f:
                        # The id keeps photos with the same name apart.
                        zip_file.writestr(f'{photo.id}-{jpeg_name(photo)}', f.read())
                except (ValueError, FileNotFoundError):
                    continue

        zip_buffer.seek(0)
        response = HttpResponse(zip_buffer, content_type='application/zip')
        response['Content-Disposition'] = 'attachment; filename="church_photos.zip"'
        return response
