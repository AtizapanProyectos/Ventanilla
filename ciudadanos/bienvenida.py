from django import forms
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods


def pendiente(user):
    return user.is_authenticated and user.is_active and user.is_staff and not user.is_superuser and not user.bienvenida_completada


class BienvenidaFuncionarioMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def process_view(self, request, view_func, view_args, view_kwargs):
        if pendiente(request.user) and request.resolver_match.url_name not in ('bienvenida_funcionario', 'cerrar_sesion'):
            return redirect('bienvenida_funcionario')

    def __call__(self, request):
        return self.get_response(request)


class NombreFuncionarioForm(forms.Form):
    nombre = forms.CharField(label='Nombre o nombres', max_length=150, widget=forms.TextInput(attrs={
        'autocomplete': 'given-name', 'placeholder': 'Escribe tu nombre', 'autocapitalize': 'words',
    }))
    apellidos = forms.CharField(label='Apellidos', max_length=150, widget=forms.TextInput(attrs={
        'autocomplete': 'family-name', 'placeholder': 'Escribe tus apellidos', 'autocapitalize': 'words',
    }))


@login_required(login_url='login_funcionario')
@never_cache
@require_http_methods(['GET', 'POST'])
def iniciar(request):
    user = request.user
    if not user.is_staff or not user.is_active:
        raise PermissionDenied
    if not pendiente(user):
        return redirect('panel_funcionario')
    form = NombreFuncionarioForm(request.POST if request.method == 'POST' else None)
    if request.method == 'POST' and form.is_valid():
        user.nombre = form.cleaned_data['nombre']
        user.apellidos = form.cleaned_data['apellidos']
        user.bienvenida_completada = True
        user.save(update_fields=['nombre', 'apellidos', 'bienvenida_completada'])
        return redirect('panel_funcionario')
    return render(request, 'ventanilla/bienvenida_funcionario.html', {'formulario': form})
