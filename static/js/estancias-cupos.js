(() => {
  const boton = document.querySelector('[data-agregar-sala]');
  const plantilla = document.querySelector('[data-sala-vacia]');
  const contenedor = document.querySelector('[data-salas]');
  const total = document.querySelector('[name="salas-TOTAL_FORMS"]');
  if (!boton || !plantilla || !contenedor || !total) return;
  boton.hidden = false;
  boton.addEventListener('click', () => {
    const indice = Number(total.value);
    const fragmento = plantilla.content.cloneNode(true);
    fragmento.querySelectorAll('[name], [id], [for]').forEach(elemento => {
      ['name', 'id', 'for'].forEach(atributo => {
        if (elemento.hasAttribute(atributo)) elemento.setAttribute(atributo, elemento.getAttribute(atributo).replaceAll('__prefix__', String(indice)));
      });
    });
    contenedor.append(fragmento);
    total.value = indice + 1;
    contenedor.lastElementChild.querySelector('input:not([type="hidden"])')?.focus();
    document.querySelector('[data-salas-aviso]').textContent = 'Sala agregada. Completa sus cupos y guarda el cuadro.';
  });
})();
