FROM python:3.12-slim

# Prevent Python from writing .pyc files and enable unbuffered logs
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Install dependencies first (cached unless requirements.txt changes)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy project code
COPY . .

EXPOSE 8000

# Run Django dev server (use gunicorn for production)
CMD ["python", "manage.py", "runserver", "0.0.0.0:8000"]

#command to create docker image for this project
#docker build -t my-django-app .
#docker run -d --name my-django-app -p 8000:8000 --env-file .env -e DB_HOST=host.docker.internal my-django-app