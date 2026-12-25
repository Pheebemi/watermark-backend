from urllib.parse import quote

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import Storage
from django.utils.deconstruct import deconstructible
from vercel.blob import sync as blob
from vercel.blob.errors import BlobNotFoundError


@deconstructible
class VercelBlobStorage(Storage):
    """Stores media in a public Vercel Blob store.

    Credentials come from the environment variables Vercel adds when a store
    is connected to the project.
    """

    def _save(self, name, content):
        content.seek(0)
        return blob.put_blob(name, content.read(), access='public').pathname

    def _open(self, name, mode='rb'):
        try:
            result = blob.get_blob(name, access='public')
        except BlobNotFoundError as exc:
            raise FileNotFoundError(name) from exc
        return ContentFile(result.body, name=name)

    def delete(self, name):
        try:
            blob.delete_blob(name)
        except BlobNotFoundError:
            pass

    def delete_many(self, names):
        """Delete files in as few requests as possible."""
        for start in range(0, len(names), 100):
            blob.delete_blob(names[start:start + 100])

    def exists(self, name):
        # Names are random, and put_blob refuses to overwrite an existing file.
        return False

    def url(self, name):
        store_id = settings.BLOB_STORE_ID.removeprefix('store_')
        if not store_id:
            # Tokens look like vercel_blob_rw_<store id>_<secret>.
            store_id = settings.BLOB_READ_WRITE_TOKEN.split('_')[3]
        return f'https://{store_id.lower()}.public.blob.vercel-storage.com/{quote(name)}'
