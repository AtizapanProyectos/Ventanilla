const adultoForm = document.querySelector('[data-adulto-form]');
if (adultoForm) {
    const tipo = adultoForm.querySelector('[name="servicio"]');
    const campos = ['desacuerdos', 'juicio_violencia', 'amenazas', 'voluntad', 'comprension', 'riesgo', 'igualdad'];
    const actualizar = () => campos.forEach(nombre => {
        const campo = adultoForm.querySelector('[name="' + nombre + '"]');
        if (campo) campo.closest('.dif-field').hidden = tipo.value !== 'convenio';
    });
    tipo.addEventListener('change', actualizar);
    actualizar();
    const solicitante = adultoForm.querySelector('[name="solicitante"]');
    const actualizarPersona = () => ['nombre_adulto', 'parentesco'].forEach(nombre => {
        const campo = adultoForm.querySelector('[name="' + nombre + '"]');
        if (!campo) return;
        const otraPersona = solicitante.value !== 'Persona adulta mayor';
        campo.closest('.dif-field').hidden = !otraPersona;
        campo.required = otraPersona;
    });
    solicitante.addEventListener('change', actualizarPersona);
    actualizarPersona();
}
