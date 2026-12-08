from django import forms
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods
from django.db import transaction
from .sedes_socio import requiere_sede, asignaciones
from .models import SedeSocial


def pendiente(user):
    return user.is_authenticated and user.is_active and user.is_staff and not user.is_superuser and (not user.bienvenida_completada or requiere_sede(user))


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
    elegir_sede=requiere_sede(user)
    if elegir_sede:
        form.fields['sede'] = forms.ModelChoiceField(label='¿En qué sede trabajas?',
            queryset=SedeSocial.objects.filter(activa=True,horariosocial__tramite__servicio_procuraduria='socioeconomico').distinct(),
            empty_label='Selecciona tu sede',help_text='Verás únicamente los registros de la sede que elijas. Administración puede actualizar tu asignación.')
        form.initial.update(nombre=user.nombre,apellidos=user.apellidos)
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            user.nombre = form.cleaned_data['nombre']
            user.apellidos = form.cleaned_data['apellidos']
            user.bienvenida_completada = True
            user.save(update_fields=['nombre', 'apellidos', 'bienvenida_completada'])
            if elegir_sede:
                for asignacion in asignaciones(user).filter(todas_las_sedes=False):
                    asignacion.sedes.set([form.cleaned_data['sede']])
        return redirect('panel_funcionario')
    return render(request, 'ventanilla/bienvenida_funcionario.html', {'formulario': form,'elegir_sede':elegir_sede})
