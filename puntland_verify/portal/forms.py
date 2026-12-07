from django import forms

from documents.imaging import normalize_photo


def _field_for(kind, label, required):
    if kind == "date":
        return forms.DateField(label=label, required=required,
                               widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"))
    if kind == "number":
        return forms.IntegerField(label=label, required=required)
    if kind == "textarea":
        return forms.CharField(label=label, required=required, widget=forms.Textarea(attrs={"rows": 3}))
    return forms.CharField(label=label, required=required, max_length=200)


class DocumentForm(forms.Form):
    """Core fields plus whatever the DocumentType's fields_schema declares.

    fields_schema examples:
      {"plot_no": "text", "dob": "date"}
      {"plot_no": {"type": "text", "label": "Plot number", "required": false}}
    """
    holder_name = forms.CharField(max_length=200)
    photo = forms.ImageField(required=False)

    def __init__(self, doc_type, *args, instance=None, allow_issue_now=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.doc_type = doc_type
        if allow_issue_now:
            self.fields["issue_now"] = forms.BooleanField(
                required=False, initial=True, label="Issue immediately (super admin, no approval needed)")
        self.extra_keys = []
        for key, spec in (doc_type.fields_schema or {}).items():
            if isinstance(spec, dict):
                kind, label, required = spec.get("type", "text"), spec.get("label"), spec.get("required", True)
            else:
                kind, label, required = spec, None, True
            self.fields[f"x_{key}"] = _field_for(kind, label or key.replace("_", " ").title(), required)
            self.extra_keys.append(key)
        if instance is not None:
            self.fields["holder_name"].initial = instance.holder_name
            for key in self.extra_keys:
                self.fields[f"x_{key}"].initial = (instance.data or {}).get(key)

    def clean_photo(self):
        photo = self.cleaned_data.get("photo")
        if photo and photo.size > 5 * 1024 * 1024:
            raise forms.ValidationError("Photo must be under 5 MB.")
        if photo:
            try:
                return normalize_photo(photo)  # resized JPEG, metadata removed
            except Exception:
                raise forms.ValidationError("Could not read that image.")
        return photo

    def build_data(self):
        data = {}
        for key in self.extra_keys:
            value = self.cleaned_data.get(f"x_{key}")
            if value is None or value == "":
                continue
            data[key] = value.isoformat() if hasattr(value, "isoformat") else value
        return data


class RevokeForm(forms.Form):
    reason = forms.CharField(widget=forms.Textarea(attrs={"rows": 3}), max_length=500)
