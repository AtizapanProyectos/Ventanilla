# Estancias infantiles y Procuraduría del Adulto Mayor

## Referencias y decisiones

Se utilizaron los tres adjuntos recibidos el 25 de noviembre de 2026. El usuario confirmó que el PDF `DATOS ESTANCIAS INFANTILES UBICACIONES.pdf` prevalece sobre el Word para las estancias: direcciones, teléfonos, mapas, lunes a viernes de 08:30 a 14:00 y cinco citas por estancia y día. Para Mónica Pretelini se utiliza Calle México 68 y teléfono 5562851420, conforme al PDF.

Las cinco estancias ya se registran con ambos trámites: cita e inscripción. Se ofrecen intervalos de 30 minutos configurables, con una sola reserva por horario y límite conjunto de cinco citas al día, compartido por ambos trámites de cada sede.

El Word `ventanilla unicaaaaaa.docx` aporta cuatro sedes para estudios socioeconómicos: DIF Central, Emiliano Zapata, San Lorenzo y Unidad de Atención Psicológica Integral de Niñas, Niños y Adolescentes. Su indicación «Lunes y Viernes, 9:00 a 14:00» se conserva literalmente. Los horarios anteriores configurados por el administrador se conservan. También se completa la dirección del DIF Central utilizada por la agenda psicológica.

Los formatos de inscripción originales no estaban disponibles. El usuario autorizó crear formatos nuevos con los logos del Ayuntamiento y del DIF, conservando la posibilidad de sustituirlos posteriormente.

## Estancias infantiles

El titular de la cuenta selecciona un beneficiario existente o registra a un menor. Se precargan los datos de contacto y domicilio disponibles. Puede solicitar una cita o iniciar una inscripción, elegir la estancia y reservar un horario. La cita no implica inscripción automática.

La inscripción captura datos del menor, tutor o tutora, teléfonos, domicilio, compromiso de salud y personas autorizadas. Se recomienda registrar cinco contactos; no se exige ese mínimo. Cada persona indica si puede ingresar/recoger al menor o si es contacto de emergencia. Las fotografías se pueden completar antes del cierre.

El personal trabaja desde el panel de funcionarios. Puede revisar el expediente, solicitar correcciones, guardar la captura y finalizar la inscripción a partir de la fecha de una cita programada. Para finalizar se requieren grupo/sala, titular de sala y fotografías de los contactos. No se crean cuentas de menores: el expediente permanece bajo su cuenta responsable.

Al finalizar se generan y conservan estos siete documentos:

1. Ficha de identificación del menor.
2. Datos de tutores o tutoras.
3. Directorio de contactos de emergencia.
4. Carta compromiso de salud.
5. Constancia de inscripción.
6. Personas autorizadas para recoger al menor.
7. Personas autorizadas exclusivamente para emergencias.

Se genera un PDF por formato, un expediente PDF completo y una captura Word editable. Incluyen logos institucionales, datos precargados, fotografías y espacios para firmas manuscritas. La firma no se inventa ni se agrega automáticamente. La cuenta responsable y el personal autorizado pueden descargar los documentos. Las copias firmadas pueden integrarse después; sustituyen la versión de impresión correspondiente en el PDF del expediente.

Un fallo al generar los documentos conserva la captura y la cita programada. Un reenvío después del cierre no duplica la inscripción. Las fotografías y los documentos se guardan en la base de datos y requieren autenticación y autorización para abrirse. Eliminar al ciudadano elimina sus registros relacionados en cascada.

## Sustituir los formatos cuando aparezcan los originales

En Django Admin → **Formatos originales de estancias**, cargar el archivo para el tipo correspondiente. Solamente se sustituye ese tipo; los documentos ya archivados no se regeneran.

- Word DOCX: utilizar marcadores de texto como `{{nombre}}`, `{{curp}}`, `{{folio}}`, `{{grupo}}`, `{{titular_sala}}`, `{{nombre_responsable}}`, `{{estancia}}`, `{{domicilio}}`, `{{fecha_inscripcion}}`, `{{contactos_emergencia}}` o `{{autorizados_recoger}}`. Los marcadores se reemplazan conservando el formato de los fragmentos de texto. LibreOffice produce el PDF.
- PDF rellenable: registrar el mapeo de nombres de campos del PDF a datos del expediente, por ejemplo `{"nombre_menor": "nombre", "folio_formato": "folio"}`. Si los nombres coinciden, se detectan automáticamente. El PDF final se entrega aplanado para impresión.
- Un PDF escaneado sin campos requiere preparar su plantilla antes de usarlo para llenado automático. Las copias ya firmadas se suben al expediente individual, no como plantillas reutilizables.

## Adultos Mayores

El trámite incluye asesoría jurídica y orientación para convenio de buenos cuidados, apoyo y mutuo respeto. Recupera datos de la cuenta, registra al solicitante y al adulto mayor atendido y captura los datos específicos del asunto. La edad del solicitante se calcula con la fecha de nacimiento. No exige archivos para pedir orientación inicial; los documentos sugeridos aparecen como recomendaciones.

Para convenio se contestan las seis preguntas del Word. Una respuesta de riesgo o que requiera valoración dirige la cita a asesoría jurídica y protección, sin negar la atención. La programación no formaliza un convenio ni garantiza su procedencia. Se muestra el aviso jurídico proporcionado.

La agenda utiliza lunes a viernes de 09:00 a 14:00 y citas de 50 minutos. El profesional se asigna entre las cuentas activas, staff, con el permiso explícito **Puede atender citas jurídicas de Adultos Mayores**, directo o por grupo. Ser superusuario por sí solo no añade profesionales a la agenda. Si aún no se ha configurado ninguna cuenta con permiso jurídico, se ofrece un cupo por horario pendiente de asignación. Si hay cuentas configuradas pero inactivas o bloqueadas, su indisponibilidad se respeta. Las reservas sin asignar ocupan el horario hasta que personal autorizado las toma al guardar su seguimiento, sin duplicar la atención. Un mismo profesional no puede tener citas superpuestas. Pueden existir citas simultáneas si hay profesionales distintos disponibles.

La cita comienza pendiente de confirmación. El personal puede confirmar, registrar valoración jurídica, atender, cancelar, marcar reprogramada o registrar inasistencia. No se permite marcar atendida/inasistencia antes de la fecha ni reactivar una cita cerrada. El ciudadano puede iniciar una nueva solicitud para otra atención. Las notas del personal no se muestran al ciudadano.

## Configuración del administrador

1. Asignar los grupos **Estancias Infantiles** y **Adultos Mayores · Personal jurídico** a las cuentas correspondientes. Las cuentas deben estar activas y ser staff. Completar nombre y apellidos del personal.
2. Completar la dirección real de la sede **Procuraduría Municipal de Protección al Adulto Mayor**. No venía en el Word; el sistema muestra que debe confirmarse y no inventa una dirección. Las cuentas con el permiso jurídico publican disponibilidad automáticamente.
3. Revisar **Sedes** y **Horarios sociales** para cambios posteriores. Las estancias tienen direcciones, teléfonos y mapas precargados.
4. Registrar fechas inhábiles, vacaciones y suspensiones en **Días inhábiles, vacaciones y suspensiones**. Sin sede ni funcionario, el bloqueo aplica a las agendas de Estancias, Procuraduría Social y Adultos Mayores; también se puede limitar a una sede, persona o combinación. Los fines de semana se excluyen por los horarios.
5. Para los nombres de personal incluidos en el Word, asignar las cuentas reales a **Procuraduría · Coordinación de Trabajo Social**, **Procuraduría · Trabajo Social** o **Procuraduría · Psicología**. No se inventaron CURP ni contraseñas para crear esas cuentas.

Las migraciones 0018 y 0019 crean las estructuras, catálogos, horarios y grupos. No eliminan solicitudes existentes ni crean cuentas de personal ficticias.
