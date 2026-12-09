from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.forms import inlineformset_factory
from django.shortcuts import get_object_or_404,redirect,render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods
from .models import ControlEstancia,SalaEstancia,RegistroInfantil
from .sedes_estancias import controles,puede_gestionar,estado_recepcion,cupos_pendientes
from .infantiles import personal


class ControlForm(forms.ModelForm):
    class Meta:
        model=ControlEstancia
        fields=('cupos_confirmados','recepcion_pausada')


SalasFormSet=inlineformset_factory(ControlEstancia,SalaEstancia,fields=('nombre','capacidad','matricula_reportada'),extra=1,can_delete=False)


@login_required(login_url='login_funcionario')
@never_cache
@require_http_methods(['GET','POST'])
def panel(request):
    if not personal(request.user):raise PermissionDenied
    sedes=controles(request.user)
    id_control=request.POST.get('control') or request.GET.get('control')
    control=get_object_or_404(sedes,pk=id_control) if id_control else sedes.first()
    gestionar=puede_gestionar(request.user)
    form=ControlForm(instance=control)
    salas=SalasFormSet(instance=control,prefix='salas') if control else None
    if request.method=='POST':
        if not gestionar or not control:raise PermissionDenied
        if request.POST.get('accion') in ('pausar_todas','abrir_todas'):
            # Solo la coordinación con ámbito general puede operar todas las estancias.
            from .sedes_estancias import asignaciones
            if not request.user.is_superuser and not asignaciones(request.user).filter(todas_las_sedes=True,puede_gestionar_cupos=True).exists():raise PermissionDenied
            sedes.update(recepcion_pausada=request.POST['accion']=='pausar_todas')
            messages.success(request,'Se actualizó la recepción de nuevas solicitudes. Las citas existentes se conservan.')
            return redirect('panel_estancias')
        with transaction.atomic():
            control=ControlEstancia.objects.select_for_update().get(pk=control.pk)
            form=ControlForm(request.POST,instance=control)
            salas=SalasFormSet(request.POST,instance=control,prefix='salas')
            valido=form.is_valid() and salas.is_valid()
            if valido and form.cleaned_data['cupos_confirmados'] and not any(f.cleaned_data.get('nombre') for f in salas.forms):
                form.add_error('cupos_confirmados','Registra al menos una sala con sus cupos reales antes de confirmar el cuadro.')
                valido=False
            if valido:
                form.save();salas.save()
                messages.success(request,'Cuadro de cupos actualizado. Las nuevas inscripciones se sumarán automáticamente a la matrícula.')
                return redirect(request.path+'?control='+str(control.pk))
    registros=RegistroInfantil.objects.filter(sede=control.sede).select_related('solicitud__persona_social','solicitud__ciudadano','solicitud__tramite','sala') if control else RegistroInfantil.objects.none()
    from .asignaciones import restringido,tramites_usuario
    if restringido(request.user):
        registros=registros.filter(solicitud__tramite__in=tramites_usuario(request.user))
    matricula=registros.filter(estado='Inscrito').count()
    return render(request,'ventanilla/estancias_panel.html',dict(controles=sedes,control=control,gestionar=gestionar,
        cupos_pendientes=cupos_pendientes(request.user).count(),
        formulario=form,salas_form=salas,salas=control.salas.all() if control else [],
        registros=Paginator(registros.order_by('-pk'),25).get_page(request.GET.get('pagina')),matricula=matricula,
        recepcion=estado_recepcion(control.sede) if control else (False,'No hay una estancia asignada. Solicita a coordinación que configure tu acceso.')))
