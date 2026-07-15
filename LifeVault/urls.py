"""
URL configuration for LifeVault project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.0/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import path
from django.conf import settings
from django.conf.urls.static import static
from django.contrib.auth import views as auth_views
from documents import views

urlpatterns = [
    path('admin/', admin.site.urls),

    # 1. Root address now goes directly to your custom login page
    path('', auth_views.LoginView.as_view(template_name='documents/login.html'), name='login'),

    # 2. Move the dashboard view to its own unique path
    path('dashboard/', views.dashboard, name='dashboard'),

    # 3. Keep registration and background engine features intact
    path('register/', views.register_view, name='register'),
    path('logout/', views.logout_view, name='logout'),
    path('scan-async/', views.scan_document_async, name='scan_async'),
    path('delete/<int:doc_id>/', views.delete_document, name='delete_document'),
    path('edit/<int:doc_id>/', views.edit_document, name='edit_document'),
    path('folders/manage/', views.manage_categories, name='manage_categories'),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)