from django.shortcuts import render, redirect
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import UserCreationForm  # Added for registration
from django.contrib.auth import logout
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
        form.fields['category'].queryset = Category.objects.filter(user=request.user)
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
        form.fields['category'].queryset = Category.objects.filter(user=request.user)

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
        try:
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
            category_id = cat_obj.id
            error_message = None
        except Exception as e:
            print(f"OCR Exception: {e}")
            final_date = ""
            category_id = None
            error_message = "OCR engine could not be loaded due to system security policy. Please input details manually."

        # 4. Clean up the temporary file from disk storage
        if default_storage.exists(temp_path):
            default_storage.delete(temp_path)

        if error_message:
            return JsonResponse({
                'success': False,
                'error': error_message
            })

        # 5. Return JSON payload metrics directly to the browser view
        return JsonResponse({
            'success': True,
            'detected_date': str(final_date) if final_date else "",
            'category_id': category_id,
            'suggested_name': os.path.splitext(uploaded_file.name)[0]
        })

    return JsonResponse({'success': False, 'error': 'Invalid file upload request'})


def logout_view(request):
    """
    Handles user logout and redirects back to the login view page.
    """
    logout(request)
    messages.success(request, 'Successfully logged out of LifeVault.')
    return redirect('login')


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


@login_required
def edit_document(request, doc_id):
    document = Document.objects.filter(id=doc_id, user=request.user).first()
    if not document:
        return JsonResponse({'success': False, 'error': 'Document not found'}, status=404)

    if request.method == 'POST':
        form = DocumentForm(request.POST, request.FILES, instance=document)
        form.fields['category'].queryset = Category.objects.filter(user=request.user)
        if form.is_valid():
            document = form.save()
            messages.success(request, f"Successfully updated '{document.name}'.")

            ActivityLog.objects.create(
                user=request.user,
                action="Document Updated",
                details=f"Updated: {document.name} (ID: {document.id})"
            )
            return redirect('dashboard')
        else:
            messages.error(request, "Failed to update document. Please check the inputs.")
            return redirect('dashboard')

    return JsonResponse({
        'id': document.id,
        'name': document.name,
        'category_id': document.category.id if document.category else '',
        'expiration_date': str(document.expiration_date) if document.expiration_date else '',
        'file_url': document.file.url if document.file else ''
    })


@login_required
def delete_document(request, doc_id):
    document = Document.objects.filter(id=doc_id, user=request.user).first()
    if not document:
        messages.error(request, "Document not found.")
        return redirect('dashboard')

    if request.method == 'POST':
        doc_name = document.name
        document.delete()
        messages.success(request, f"Successfully deleted '{doc_name}' from your vault.")

        ActivityLog.objects.create(
            user=request.user,
            action="Document Deleted",
            details=f"Deleted: {doc_name}"
        )
        return redirect('dashboard')

    return redirect('dashboard')


@login_required
def manage_categories(request):
    if request.method == 'POST':
        action = request.POST.get('action')
        
        if action == 'add':
            name = request.POST.get('name', '').strip()
            color = request.POST.get('color', 'blue')
            if name:
                existing = Category.objects.filter(name__iexact=name, user=request.user).first()
                if existing:
                    messages.error(request, f"Folder '{name}' already exists.")
                else:
                    Category.objects.create(name=name, color=color, user=request.user)
                    messages.success(request, f"Folder '{name}' successfully created.")
                    
                    ActivityLog.objects.create(
                        user=request.user,
                        action="Folder Created",
                        details=f"Created folder: {name} (color: {color})"
                    )
            else:
                messages.error(request, "Folder name cannot be empty.")

        elif action == 'edit':
            cat_id = request.POST.get('category_id')
            name = request.POST.get('name', '').strip()
            color = request.POST.get('color', 'blue')
            category = Category.objects.filter(id=cat_id, user=request.user).first()
            if category:
                if name:
                    old_name = category.name
                    category.name = name
                    category.color = color
                    category.save()
                    messages.success(request, f"Updated Folder '{old_name}' to '{name}' with color '{color}'.")
                    
                    ActivityLog.objects.create(
                        user=request.user,
                        action="Folder Updated",
                        details=f"Updated folder: {old_name} -> {name} (color: {color})"
                    )
                else:
                    messages.error(request, "Folder name cannot be empty.")
            else:
                messages.error(request, "Folder not found.")

        elif action == 'delete':
            cat_id = request.POST.get('category_id')
            category = Category.objects.filter(id=cat_id, user=request.user).first()
            if category:
                cat_name = category.name
                category.delete()
                messages.success(request, f"Folder '{cat_name}' and its association to files were successfully deleted.")
                
                ActivityLog.objects.create(
                    user=request.user,
                    action="Folder Deleted",
                    details=f"Deleted folder: {cat_name}"
                )
            else:
                messages.error(request, "Folder not found.")
                
    return redirect('dashboard')