# ECWA 2 Jalingo photo watermark

A Django app that stamps the Media Team logo on church photos. It serves both
the web page (`/`) and the API (`/api/v1/`), so there is no separate frontend.

- Page: `apps/photos/templates/photos/index.html`
- Styles and script: `apps/photos/static/photos/`
- Logo: `media/watermark/logo.png` (used on the page and on the photos)

## Run locally

    pip install -r requirements.txt
    python manage.py migrate
    python manage.py runserver

Without the variables below it uses SQLite and the local `media/` folder.
Run the tests with `python manage.py test`.

## Deploy to Vercel with Neon and Blob

1. Import this repository as a Vercel project.
2. Under Storage, connect a Neon database and a **public** Blob store. This adds
   `DATABASE_URL` and the Blob variables.
3. Add `SECRET_KEY`, a long random value:
   `python -c "import secrets; print(secrets.token_urlsafe(50))"`
4. If you use your own domain, set `ALLOWED_HOSTS` to it.
5. Deploy. Migrations run during the build.

Photos are deleted once they are older than `PHOTO_RETENTION_MINUTES`
(default 60), when the next upload comes in.
