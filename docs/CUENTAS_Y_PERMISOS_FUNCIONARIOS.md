# Cuentas y permisos de funcionarios

Cada cuenta operativa está asignada a un trámite específico. No se asignan áreas ni se otorgan privilegios de superusuario.

En Admin → **Asignaciones de funcionarios por área o trámite**, buscar el usuario:
- **Acciones permitidas** permite habilitar o retirar consulta, validación/confirmación, captura, finalización/asistencia, cancelación/reprogramación y descarga.
- **Permisos específicos** es opcional. Al activar «Usar solamente los permisos seleccionados», elegir los permisos técnicos necesarios. La lista vacía deshabilita el acceso operativo. Desactivado conserva los permisos completos propios del trámite.
- Una asignación inactiva retira el acceso. Conservar la fila al desactivarla; no borrarla para revocar acceso.
- Las asignaciones nunca permiten operar trámites distintos aunque se seleccione un permiso de otro servicio.

Las cuentas operan por **Acceso de funcionarios**. Los identificadores internos se introducen en el campo CURP del acceso existente; no representan CURP de personas reales. Los administradores modifican sus nombres, correo y contraseña en **Ciudadanos**. En Medicina y Dental también deben completar el nombre profesional y su cédula reales antes de operar.

Los permisos técnicos y las acciones se aplican conjuntamente: el permiso de captura puede ser necesario para finalizar un formulario clínico; deshabilitar una acción la bloquea aunque el botón aún aparezca en algún formulario. No se permite deshacer una cancelación o reapertura que el flujo original ya prohíba.

Las contraseñas individuales se entregan exclusivamente en un archivo local privado. No se incorporan al código, migraciones ni repositorio.
