from pathlib import Path

import dj_database_url
from decouple import Csv, config
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent

# Vercel sets VERCEL=1 during builds and at runtime.
ON_VERCEL = config('VERCEL', default='') == '1'

INSECURE_DEV_KEY = 'django-insecure-dev-key-change-in-production'
SECRET_KEY = config('SECRET_KEY', default=INSECURE_DEV_KEY)
if ON_VERCEL and SECRET_KEY == INSECURE_DEV_KEY:
    raise ImproperlyConfigured('Set SECRET_KEY in the Vercel project environment variables.')

DEBUG = config('DEBUG', default=not ON_VERCEL, cast=bool)

ALLOWED_HOSTS = config('ALLOWED_HOSTS', default='localhost,127.0.0.1', cast=Csv())
for name in ('VERCEL_URL', 'VERCEL_BRANCH_URL', 'VERCEL_PROJECT_PRODUCTION_URL'):
    host = config(name, default='')
    if host:
        ALLOWED_HOSTS.append(host)

if ON_VERCEL:
    # Vercel terminates TLS and forwards the original scheme.
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'rest_framework',
    'rest_framework_simplejwt',
    'corsheaders',
    'apps.users',
    'apps.photos',
]

MIDDLEWARE = [
    'corsheaders.middleware.CorsMiddleware',
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'

# DATABASE_URL points at Neon in production; SQLite is used when it is not set.
DATABASE_URL = config('DATABASE_URL', default='')
if DATABASE_URL:
    # Keep connections open between requests: a new one to Neon is slow to set up.
    DATABASES = {
        'default': dj_database_url.parse(DATABASE_URL, conn_max_age=60, conn_health_checks=True)
    }
    # Neon's pooled connections do not support server-side cursors.
    DATABASES['default']['DISABLE_SERVER_SIDE_CURSORS'] = True
elif ON_VERCEL:
    raise ImproperlyConfigured('Set DATABASE_URL to the Neon connection string.')
else:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': BASE_DIR / 'db.sqlite3',
        }
    }

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'UTC'
USE_I18N = True
USE_TZ = True

STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'static'
# Serve app static files even where collectstatic has not been run.
WHITENOISE_USE_FINDERS = True
# Lets the page show the same logo file that gets stamped on photos.
STATICFILES_DIRS = [('watermark', BASE_DIR / 'media' / 'watermark')]
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'
CHURCH_LOGO_PATH = MEDIA_ROOT / 'watermark' / 'logo.png'

# Photos go to Vercel Blob when a store is connected, otherwise to MEDIA_ROOT.
BLOB_READ_WRITE_TOKEN = config('BLOB_READ_WRITE_TOKEN', default='')
BLOB_STORE_ID = config('BLOB_STORE_ID', default='')
USE_BLOB = bool(BLOB_READ_WRITE_TOKEN or BLOB_STORE_ID)

STORAGES = {
    'default': {
        'BACKEND': (
            'apps.photos.storage.VercelBlobStorage'
            if USE_BLOB
            else 'django.core.files.storage.FileSystemStorage'
        ),
    },
    'staticfiles': {
        'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage',
    },
}

# Photos older than this are deleted when the next upload comes in.
PHOTO_RETENTION_MINUTES = config('PHOTO_RETENTION_MINUTES', default=60, cast=int)

DATA_UPLOAD_MAX_MEMORY_SIZE = 104857600   # 100MB
FILE_UPLOAD_MAX_MEMORY_SIZE = 104857600   # 100MB

CORS_ALLOWED_ORIGINS = [
    "http://localhost:4321",
    "https://ecwa2.vercel.app",
]

REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': (
        'rest_framework_simplejwt.authentication.JWTAuthentication',
    ),
    'DEFAULT_PERMISSION_CLASSES': (
        'rest_framework.permissions.IsAuthenticatedOrReadOnly',
    ),
}
