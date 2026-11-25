const contactosForm = document.querySelector('[data-contactos-form]');
contactosForm?.querySelector('[data-agregar-contacto]')?.addEventListener('click', () => {
    const cantidad = contactosForm.querySelector('[name="contactos-TOTAL_FORMS"]');
    const indice = Number(cantidad.value);
    if (indice >= 15) return;
    const html = contactosForm.querySelector('[data-contacto-vacio]').innerHTML.replaceAll('__prefix__', String(indice));
    contactosForm.querySelector('[data-contactos]').insertAdjacentHTML('beforeend', html);
    cantidad.value = indice + 1;
    contactosForm.querySelector('[data-contactos] fieldset:last-child input:not([type="hidden"])')?.focus();
});
