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
}
