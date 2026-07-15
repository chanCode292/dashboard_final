from django import forms
from .models import Document


class DocumentForm(forms.ModelForm):
    class Meta:
        model = Document
        fields = ['name', 'category', 'expiration_date', 'file']
        widgets = {
            'expiration_date': forms.DateInput(attrs={'type': 'date'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Make these fields completely optional for manual entry
        self.fields['name'].required = False
        self.fields['category'].required = False
        self.fields['expiration_date'].required = False