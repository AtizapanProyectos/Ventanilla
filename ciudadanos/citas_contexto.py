from contextvars import ContextVar

actor_cita=ContextVar('actor_cita',default=None)
identidad_actor=ContextVar('identidad_actor',default=None)


class ContextoCitasMiddleware:
    def __init__(self,get_response):self.get_response=get_response
    def __call__(self,request):
        token=actor_cita.set(request.user.pk if request.user.is_authenticated else None)
        identidad=identidad_actor.set({'usuario':request.user.pk,'nombre':f'{request.user.nombre} {request.user.apellidos}'.strip() or request.user.pk} if request.user.is_authenticated else None)
        try:return self.get_response(request)
        finally:
            actor_cita.reset(token)
            identidad_actor.reset(identidad)
