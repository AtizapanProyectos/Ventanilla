(() => {
  const tutor = document.querySelector('[data-primera-psicologia]');
  const nacimiento = document.querySelector('[name="fecha_nacimiento"]');
  if (!tutor || !nacimiento) return;
  const tarjeta = tutor.closest('.dif-field');
  function actualizar() {
    const partes = nacimiento.value.split('-').map(Number);
    const hoy = new Date();
    const edad = hoy.getFullYear() - partes[0] - ((hoy.getMonth() + 1 < partes[1] || (hoy.getMonth() + 1 === partes[1] && hoy.getDate() < partes[2])) ? 1 : 0);
    const mostrar = tutor.dataset.primeraPsicologia === '1' && partes.length === 3 && edad < 18;
    tarjeta.hidden = !mostrar;
    tutor.required = mostrar;
    tutor.disabled = !mostrar;
  }
  nacimiento.addEventListener('change', actualizar);
  actualizar();
})();
