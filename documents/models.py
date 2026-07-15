from django.db import models

# Create your models here.
from django.db import models
from django.contrib.auth.models import User
from django.utils import timezone


class Category(models.Model):
    name = models.CharField(max_length=100)
    user = models.ForeignKey(User, on_delete=models.CASCADE)  # Categories unique to users
    color = models.CharField(max_length=50, default='blue')

    def __str__(self):
        return self.name


class Document(models.Model):
    STATUS_CHOICES = [
        ('ACTIVE', 'Active'),
        ('EXPIRING', 'Expiring Soon'),
        ('EXPIRED', 'Expired'),
        ('UNKNOWN', 'No Expiration Date'),
    ]

    user = models.ForeignKey(User, on_delete=models.CASCADE)
    name = models.CharField(max_length=255)
    category = models.ForeignKey(Category, on_delete=models.SET_NULL, null=True, blank=True)
    file = models.FileField(upload_to='user_documents/')
    uploaded_at = models.DateTimeField(auto_now_add=True)
    # This line is changed to allow empty entries in the database
    expiration_date = models.DateField(null=True, blank=True)

    def __str__(self):
        return self.name

    @property
    def status(self):

        if not self.expiration_date:
            return 'UNKNOWN'

        today = timezone.now().date()
        if self.expiration_date < today:
            return 'EXPIRED'
        elif (self.expiration_date - today).days <= 30:
            return 'EXPIRING'
        return 'ACTIVE'

class ActivityLog(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    action = models.CharField(max_length=255)
    details = models.TextField()
    timestamp = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.user.username} - {self.action} at {self.timestamp}"