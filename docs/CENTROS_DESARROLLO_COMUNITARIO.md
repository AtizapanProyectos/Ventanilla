# Centros de Desarrollo Comunitario

## Flujo

Cuenta existente → actividad → sede y horario → reserva y comprobante → confirmación del centro, cuando corresponda → asistencia.

No hay carga documental, requisitos ni validación de archivos. Se usan los datos del titular; también puede elegirse un beneficiario previamente registrado en su expediente. Cada reserva corresponde a una sesión de la actividad, no a la inscripción automática en todas las sesiones de un curso.

El catálogo muestra las próximas cuatro semanas y se renueva con los horarios semanales. Cada horario define actividad, sede, día, inicio, fin, cupo y si su programación está confirmada. El comprobante conserva los datos originales de la reserva aunque posteriormente cambien los nombres o se elimine un horario.

Una programación confirmada genera una cita programada. Si aún está por confirmar, la solicitud ocupa un lugar y el comprobante lo advierte; el personal confirma la reserva desde su lista. Cancelar libera el lugar. No se permiten cupos excedidos, reservas duplicadas ni actividades simultáneas para el mismo participante. Se respetan los bloqueos de agenda globales y por sede.

## Programación inicial propuesta

Los talleres y horarios siguientes se cargan como propuesta, sin afirmar que sean la oferta oficial del centro. Las sedes y sus domicilios proceden de las sedes DIF ya registradas; el administrador debe confirmar que el espacio esté disponible para cada actividad.

| Actividad | Sede propuesta | Días y horario | Cupo por sesión |
| --- | --- | --- | --- |
| Manualidades | DIF Central | Lunes 10:00–11:30 | 15 |
| Manualidades | DIF Subsistema Emiliano Zapata | Miércoles 10:00–11:30 | 15 |
| Computación básica | DIF Subsistema Emiliano Zapata | Martes 11:00–12:30 | 12 |
| Computación básica | DIF Subsistema San Lorenzo | Jueves 11:00–12:30 | 12 |
| Activación física | DIF Subsistema San Lorenzo | Lunes 09:00–10:00 | 20 |
| Activación física | DIF Central | Viernes 09:00–10:00 | 20 |

El costo se muestra como «Por confirmar en sede». No se inventan instructores, costos oficiales ni cuentas de personal.

## Configuración en Django Admin

1. En **Actividades comunitarias**, editar nombres, descripción, categoría y costo; desactivar lo que no se ofrezca.
2. En **Horarios comunitarios**, revisar las sedes, días, horarios y cupos. Marcar **Programación confirmada por el centro** cuando sean reales. Las reservas pendientes anteriores se confirman individualmente desde la lista de asistencia.
3. En **Sedes**, completar o corregir dirección, teléfono y mapa. Son sedes compartidas con otros servicios; editar su dirección también afecta su catálogo.
4. Asignar a las cuentas responsables el grupo **Centros de Desarrollo Comunitario**. Deben ser cuentas activas y staff. El permiso operativo es **Puede gestionar reservas y asistencia de Centros de Desarrollo Comunitario**.
5. Registrar suspensiones en **Días inhábiles, vacaciones y suspensiones**. Un bloqueo de sede compartida afecta los demás servicios que usan ese mismo calendario.

La operación diaria se hace desde **Panel del funcionario → Lista de asistencia**, sin entrar al Admin: elegir fecha, confirmar lugares y marcar «Asistió» o «No asistió». La asistencia se habilita desde la hora de inicio; las reservas cerradas no pueden reabrirse desde este flujo. La lista usa un formato de fichas en celular.

Para cambiar sustancialmente un horario con reservas, desactivarlo y crear uno nuevo. Las reservas anteriores conservan su comprobante. No se cancelan automáticamente al desactivar la programación; el personal debe avisar y cancelar las reservas afectadas desde la plataforma.

Las migraciones 0021 y 0022 crean modelos, permiso, catálogo inicial y horarios. No crean usuarios ni reservas ficticias en producción.
