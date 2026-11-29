(() => {
    const form = document.querySelector('[data-agenda-juridica]');
    if (!form) return;
    const days = [...form.querySelectorAll('[data-day]')];
    const panels = [...form.querySelectorAll('[data-day-panel]')];
    const summary = form.querySelector('[data-selection]');
    const submit = form.querySelector('[data-reservar]');
    if (!submit) return;
    submit.disabled = true;
    function selectDay(button) {
        days.forEach(day => day.setAttribute('aria-pressed', String(day === button)));
        panels.forEach(panel => { panel.hidden = panel.id !== button.dataset.day; });
        form.querySelectorAll('[name="turno"]').forEach(input => { input.checked = false; });
        summary.textContent = 'Selecciona un horario disponible.';
        submit.disabled = true;
    }
    form.querySelector('[data-day-list]').hidden = false;
    days.forEach(day => day.addEventListener('click', () => selectDay(day)));
    const first = days.find(day => form.querySelector('#' + day.dataset.day + ' input:not(:disabled)')) || days[0];
    if (first) selectDay(first);
    form.addEventListener('change', event => {
        if (event.target.name !== 'turno') return;
        summary.textContent = event.target.dataset.resumen;
        submit.disabled = false;
    });
    form.addEventListener('submit', event => {
        if (!form.querySelector('[name="turno"]:checked')) {
            event.preventDefault();
            summary.textContent = 'Elige un horario para solicitar tu cita.';
            return;
        }
        submit.disabled = true;
        submit.textContent = 'Enviando solicitud…';
    });
})();
