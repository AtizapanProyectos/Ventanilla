const modalidadEstudio = document.getElementById('id_modalidad');
const referenciaEstudio = document.getElementById('id_referencia');
if (modalidadEstudio && referenciaEstudio) {
    const etiqueta = document.querySelector('label[for="id_referencia"]');
    function actualizarReferenciaEstudio() {
        const modalidad = modalidadEstudio.value;
        const texto = referenciaEstudio.getAttribute(`data-label-${modalidad}`);
        if (texto && etiqueta) etiqueta.textContent = texto;
        referenciaEstudio.placeholder = referenciaEstudio.getAttribute(`data-placeholder-${modalidad}`) || '';
    }
    modalidadEstudio.addEventListener('change', actualizarReferenciaEstudio);
    actualizarReferenciaEstudio();
}
