const introBienvenida = document.querySelector('[data-welcome-intro]');
const datosBienvenida = document.querySelector('[data-welcome-form]');
if (introBienvenida && datosBienvenida) {
    if (!datosBienvenida.querySelector('[role="alert"]')) {
        introBienvenida.hidden = false;
        datosBienvenida.hidden = true;
    }
    document.querySelector('[data-start]').addEventListener('click', () => {
        introBienvenida.hidden = true;
        datosBienvenida.hidden = false;
        datosBienvenida.querySelector('h1').focus();
    });
    document.querySelector('[data-profile-form]').addEventListener('submit', evento => {
        const boton = evento.target.querySelector('[type="submit"]');
        boton.disabled = true;
        boton.textContent = 'Guardando tu nombre…';
        evento.target.setAttribute('aria-busy', 'true');
    });
}
