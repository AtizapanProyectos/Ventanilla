from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.forms import modelformset_factory,BaseModelFormSet
from django.shortcuts import get_object_or_404,render,redirect
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods
from .models import Tramite,SedeSocial,HorarioSocial,BloqueoAdultoMayor,Cita,Ciudadano,SeguimientoAdultoMayor
from .adultos_mayores import personal
from .asignaciones import permite,restringido
from .agenda_comunitaria import personal_juridico,abogados_disponibles


def autorizado(user,tramite,bandera='puede_consultar'):
    if not personal(user) or not permite(user,tramite.pk):return False
    return user.is_superuser or not restringido(user) or user.asignaciones_operativas.filter(
        Q(tramite=tramite)|Q(area_id=tramite.direccion_id),activa=True,puede_consultar=True,**({bandera:True} if bandera!='puede_consultar' else {})).exists()


class HorarioForm(forms.ModelForm):
    class Meta:
        model=HorarioSocial
        fields=('dia','inicio','fin')
        widgets={'inicio':forms.TimeInput(attrs={'type':'time'},format='%H:%M'),'fin':forms.TimeInput(attrs={'type':'time'},format='%H:%M')}

    def __init__(self,*args,tramite,sede,**kwargs):
        super().__init__(*args,**kwargs)
        self.instance.tramite=tramite;self.instance.sede=sede;self.instance.duracion=50;self.instance.cupo=1


class HorariosBase(BaseModelFormSet):
    def clean(self):
        super().clean()
        intervalos=[]
        for form in self.forms:
            d=form.cleaned_data
            if not d or d.get('DELETE') or form.errors:continue
            if any(d['dia']==dia and d['inicio']<fin and d['fin']>inicio for dia,inicio,fin in intervalos):
                raise forms.ValidationError('Los horarios del mismo día no deben cruzarse.')
            intervalos.append((d['dia'],d['inicio'],d['fin']))


Horarios=modelformset_factory(HorarioSocial,form=HorarioForm,formset=HorariosBase,extra=1,can_delete=True)


class BloqueoForm(forms.ModelForm):
    class Meta:
        model=BloqueoAdultoMayor
        fields=('desde','hasta','motivo')
        widgets={n:forms.DateInput(attrs={'type':'date'},format='%Y-%m-%d') for n in ('desde','hasta')}


@login_required(login_url='login_funcionario')
@never_cache
@require_http_methods(['GET','POST'])
def horarios(request):
    tramite=get_object_or_404(Tramite,es_adulto_mayor=True)
    if not autorizado(request.user,tramite):raise PermissionDenied
    sedes=SedeSocial.objects.filter(activa=True)
    sede_id=request.POST.get('sede') or request.GET.get('sede')
    sede=get_object_or_404(sedes,pk=sede_id) if sede_id else sedes.filter(horariosocial__tramite=tramite).first() or sedes.first()
    if not sede:raise PermissionDenied('Configura una sede de atención.')
    qs=HorarioSocial.objects.filter(tramite=tramite,sede=sede).order_by('dia','inicio')
    formulario=Horarios(queryset=qs,prefix='horarios',form_kwargs={'tramite':tramite,'sede':sede})
    bloqueo=BloqueoForm()
    gestionar=autorizado(request.user,tramite,'puede_capturar')
    if request.method=='POST':
        if not gestionar:raise PermissionDenied
        with transaction.atomic():
            Tramite.objects.select_for_update().get(pk=tramite.pk)
            accion=request.POST.get('accion')
            if accion=='horarios':
                formulario=Horarios(request.POST,queryset=qs,prefix='horarios',form_kwargs={'tramite':tramite,'sede':sede})
                if formulario.is_valid():
                    formulario.save();messages.success(request,'Horarios actualizados. Las citas existentes se conservan; revisa si alguna necesita reprogramación.')
                    return redirect(request.path+'?sede='+str(sede.pk))
            elif accion=='bloquear':
                bloqueo=BloqueoForm(request.POST,instance=BloqueoAdultoMayor(tramite=tramite,sede=sede))
                if bloqueo.is_valid():
                    bloqueo.save();messages.success(request,'Fechas bloqueadas para nuevas citas de Adulto Mayor. Las citas existentes se conservan.')
                    return redirect(request.path+'?sede='+str(sede.pk))
            elif accion=='retirar':
                get_object_or_404(BloqueoAdultoMayor,pk=request.POST.get('bloqueo'),tramite=tramite,sede=sede).delete()
                return redirect(request.path+'?sede='+str(sede.pk))
    return render(request,'ventanilla/adulto_horarios.html',dict(tramite=tramite,sedes=sedes,sede=sede,formulario=formulario,bloqueo=bloqueo,
        bloqueos=BloqueoAdultoMayor.objects.filter(tramite=tramite,sede=sede).order_by('-desde'),gestionar=gestionar))


class ReprogramarForm(forms.Form):
    sede=forms.ModelChoiceField(queryset=SedeSocial.objects.none())
    fecha=forms.DateField(widget=forms.DateInput(attrs={'type':'date'},format='%Y-%m-%d'))
    hora=forms.TimeField(widget=forms.TimeInput(attrs={'type':'time'},format='%H:%M'))
    funcionario=forms.ModelChoiceField(label='Personal jurídico',queryset=Ciudadano.objects.none())
    motivo=forms.CharField(label='Motivo de la reprogramación',max_length=2000,widget=forms.Textarea(attrs={'rows':3}))

    def __init__(self,*args,tramite,**kwargs):
        super().__init__(*args,**kwargs)
        self.fields['sede'].queryset=SedeSocial.objects.filter(activa=True,horariosocial__tramite=tramite).distinct()
        self.fields['funcionario'].queryset=personal_juridico()
        self.fields['funcionario'].label_from_instance=lambda u:f'{u.nombre} {u.apellidos} ({u.pk})'.strip()


@login_required(login_url='login_funcionario')
@never_cache
@require_http_methods(['GET','POST'])
def reprogramar(request,pk):
    cita=get_object_or_404(Cita.objects.select_related('solicitud__adulto_mayor','tramite'),pk=pk,tramite__es_adulto_mayor=True)
    if not autorizado(request.user,cita.tramite,'puede_cancelar'):raise PermissionDenied
    registro=cita.solicitud.adulto_mayor
    form=ReprogramarForm(request.POST if request.method=='POST' else None,tramite=cita.tramite,
        initial=dict(sede=registro.datos.get('sede_id'),fecha=cita.fecha,hora=cita.hora,funcionario=cita.funcionario_id))
    if request.method=='POST' and form.is_valid():
        with transaction.atomic():
            Tramite.objects.select_for_update().get(pk=cita.tramite_id)
            usuario=Ciudadano.objects.select_for_update().get(pk=form.cleaned_data['funcionario'].pk)
            cita=Cita.objects.select_for_update().get(pk=cita.pk)
            from .models import SolicitudAdultoMayor
            registro=SolicitudAdultoMayor.objects.select_for_update().get(pk=registro.pk)
            datos=form.cleaned_data;sede=datos['sede'];fecha=datos['fecha'];hora=datos['hora']
            from .procuraduria import _turnos
            from .citas_medicas import en_ventana
            if cita.estado in ('Atendida','Cancelada','Reprogramada','No asistió'):
                form.add_error(None,'Esta cita ya está cerrada. Conserva el historial e inicia una nueva solicitud.')
            elif not en_ventana(fecha,hora,timezone.localtime()) or hora not in dict(_turnos(cita.tramite,sede,fecha)) or usuario not in abogados_disponibles(fecha,hora,sede,excluir=cita.pk):
                form.add_error(None,'El horario está ocupado, bloqueado o fuera de atención. Elige un turno disponible de 50 minutos, de 09:00 a 14:00.')
            else:
                anterior=dict(fecha=cita.fecha.isoformat(),hora=cita.hora.isoformat(),sede_id=registro.datos.get('sede_id'),funcionario=cita.funcionario_id,estado=cita.estado)
                cita.fecha=fecha;cita.hora=hora;cita.funcionario=usuario;cita.estado='Programada';cita.save(update_fields=['fecha','hora','funcionario','estado'])
                registro.datos={**registro.datos,'sede_id':sede.pk,'sede_nombre':sede.nombre,'sede_direccion':sede.direccion};registro.estado='Confirmada';registro.save(update_fields=['datos','estado','actualizado'])
                SeguimientoAdultoMayor.objects.create(registro=registro,funcionario=request.user,estado_anterior=anterior['estado'],estado_nuevo='Reprogramada',comentario=datos['motivo'],
                    datos={'anterior':anterior,'nueva':dict(fecha=fecha.isoformat(),hora=hora.isoformat(),sede_id=sede.pk,funcionario=usuario.pk)})
                return redirect('adulto_detalle',cita.solicitud_id)
    return render(request,'ventanilla/adulto_reprogramar.html',{'cita':cita,'formulario':form})
