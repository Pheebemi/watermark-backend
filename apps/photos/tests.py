import io
import tempfile
import zipfile
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image
from rest_framework.test import APIClient

from .models import Photo


def photo_file(name='choir.png', size=(400, 300)):
    buffer = io.BytesIO()
    Image.new('RGB', size, 'green').save(buffer, 'PNG')
    return SimpleUploadedFile(name, buffer.getvalue(), content_type='image/png')


class PhotoTests(TestCase):
    def setUp(self):
        media = tempfile.TemporaryDirectory()
        self.addCleanup(media.cleanup)
        settings = override_settings(MEDIA_ROOT=media.name)
        settings.enable()
        self.addCleanup(settings.disable)

    def staff(self):
        client = APIClient()
        client.force_authenticate(get_user_model()(username='staff', is_staff=True))
        return client

    def upload(self, *files):
        return self.client.post(reverse('photo-upload'), {'images': files}).json()['data']

    def test_home_page(self):
        self.assertContains(self.client.get('/'), 'Choose photos')

    def test_photos_cannot_be_browsed_publicly(self):
        photo_id = self.upload(photo_file())['processed'][0]['id']
        for url in (
            reverse('photo-list'),
            reverse('photo-detail', args=[photo_id]),
            reverse('photo-download-single', args=[photo_id]),
        ):
            self.assertEqual(self.client.get(url).status_code, 401)
        self.assertEqual(self.client.post(reverse('photo-download-zip')).status_code, 401)

    def test_upload_stamps_and_downloads(self):
        photo_id = self.upload(photo_file())['processed'][0]['id']
        response = self.staff().get(reverse('photo-download-single', args=[photo_id]))
        self.assertIn('choir.jpg', response['Content-Disposition'])
        image = Image.open(io.BytesIO(response.content))
        self.assertEqual((image.format, image.size), ('JPEG', (400, 300)))
        # The logo changes the bottom of the photo and leaves the top alone.
        self.assertEqual(len(image.crop((0, 0, 400, 100)).getcolors()), 1)
        self.assertGreater(len(image.crop((120, 200, 280, 280)).getcolors(100000)), 1)

    def test_bad_file_does_not_stop_the_others(self):
        data = self.upload(SimpleUploadedFile('notes.jpg', b'nope'), photo_file())
        self.assertEqual(len(data['processed']), 1)
        self.assertEqual(data['errors'][0]['file'], 'notes.jpg')
        self.assertEqual(Photo.objects.count(), 1)

    def test_zip_keeps_photos_with_the_same_name(self):
        ids = [p['id'] for p in self.upload(photo_file(), photo_file())['processed']]
        response = self.staff().post(
            reverse('photo-download-zip'), {'ids': ids}, format='json'
        )
        self.assertEqual(len(set(zipfile.ZipFile(io.BytesIO(response.content)).namelist())), 2)

    def test_old_photos_are_deleted_on_next_upload(self):
        self.upload(photo_file())
        old = Photo.objects.get()
        Photo.objects.update(created_at=timezone.now() - timedelta(days=1))
        self.upload(photo_file())
        self.assertFalse(Photo.objects.filter(pk=old.pk).exists())
        self.assertFalse(old.watermarked.storage.exists(old.watermarked.name))
