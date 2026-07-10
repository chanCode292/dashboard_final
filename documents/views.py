from django.shortcuts import render, redirect
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import UserCreationForm  # Added for registration
from django.core.files.storage import default_storage
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from .models import Document, Category, ActivityLog
from .forms import DocumentForm
from .ocr_utils import preprocess_image, extract_text, find_expiration_date, parse_date
import os


@login_required
def dashboard(request):
    user_docs = Document.objects.filter(user=request.user)

    if request.method == 'POST':
        form = DocumentForm(request.POST, request.FILES)
        if form.is_valid():
            document = form.save(commit=False)
            document.user = request.user

            # Para double check ni ha input data
            uploaded_file = request.FILES['file']
            document.file = uploaded_file

            if not document.name:
                document.name = os.path.splitext(uploaded_file.name)[0]

            # Automatically assign a fallback category based on the file name
            # if wa edi wa.
            if not document.category:
                cat_name = "Licenses" if "license" in document.name.lower() else "Government IDs"
                cat_obj, _ = Category.objects.get_or_create(name=cat_name, user=request.user)
                document.category = cat_obj

            # Save the final values confirmed by the user directly to SQLite
            document.save()

            messages.success(request, f"Successfully saved '{document.name}' to your vault.")

            ActivityLog.objects.create(
                user=request.user,
                action="Document Saved",
                details=f"Saved: {document.name} with Expiry: {document.expiration_date}"
            )
            return redirect('dashboard')
    else:
        form = DocumentForm()

    # Para sure if asa ang exp ug active
    total_docs = user_docs.count()
    active_count = sum(1 for d in user_docs if d.status == 'ACTIVE')
    expiring_count = sum(1 for d in user_docs if d.status == 'EXPIRING')
    expired_count = sum(1 for d in user_docs if d.status == 'EXPIRED')
    recent_uploads = user_docs.order_by('-uploaded_at')[:5]
    recent_activities = ActivityLog.objects.filter(user=request.user).order_by('-timestamp')[:5]

    context = {
        'form': form, 'total_docs': total_docs, 'active_count': active_count,
        'expiring_count': expiring_count, 'expired_count': expired_count,
        'recent_uploads': recent_uploads, 'recent_activities': recent_activities,
    }
    return render(request, 'documents/dashboard.html', context)


@csrf_exempt  # Allows background JavaScript fetch requests to submit files safely
@login_required
def scan_document_async(request):
    """
    Step 1: Background Engine View.
    Processes the image using EasyOCR and returns the data immediately as JSON
    so the user can check and adjust it before saving.
    """
    if request.method == 'POST' and request.FILES.get('file'):
        uploaded_file = request.FILES['file']

        # 1. Save file temporarily to disk storage
        temp_path = default_storage.save(f'temp_ocr/{uploaded_file.name}', uploaded_file)
        full_temp_path = default_storage.path(temp_path)

        # 2. Run the EasyOCR spatial text parsing layout engine
        preprocessed_path = preprocess_image(full_temp_path)
        raw_ocr_results = extract_text(preprocessed_path)
        raw_date_string = find_expiration_date(raw_ocr_results)
        final_date = parse_date(raw_date_string)

        # Flatten array results into text rows for terminal output and classification check
        flat_text_log = "\n".join([item[1] for item in raw_ocr_results])

        # --- Debugging Terminal Outputs ---
        print("\n================ LIVE PREVIEW OCR SCAN ================")
        print(flat_text_log if flat_text_log else "[No readable text found]")
        print("=======================================================")
        print(f"Detected Expiration Date: {final_date}")
        print("=======================================================\n")

        # 3. Predict Category based on document text
        cat_name = "Licenses" if "license" in flat_text_log.lower() else "Government IDs"
        cat_obj, _ = Category.objects.get_or_create(name=cat_name, user=request.user)

        # 4. Clean up the temporary file from disk storage
        if default_storage.exists(temp_path):
            default_storage.delete(temp_path)

        # 5. Return JSON payload metrics directly to the browser view
        return JsonResponse({
            'success': True,
            'detected_date': str(final_date) if final_date else "",
            'category_id': cat_obj.id,
            'suggested_name': os.path.splitext(uploaded_file.name)[0]
        })

    return JsonResponse({'success': False, 'error': 'Invalid file upload request'})


def register_view(request):
    """
    Handles user creation for LifeVault. Redirects to login page upon success.
    """
    if request.user.is_authenticated:
        return redirect('dashboard')

    if request.method == 'POST':
        form = UserCreationForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, 'Account created successfully! You can now log in.')
            return redirect('login')
    else:
        form = UserCreationForm()

    return render(request, 'documents/register.html', {'form': form})