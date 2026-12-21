// Advisory lookup; the server repeats the check transactionally on every POST.
document.addEventListener('DOMContentLoaded', () => {
    const warning = document.querySelector('[data-incident-warning]');
    if (!warning) return;
    const form = warning.closest('form');
    const createFields = form.querySelector('[data-incident-create-fields]');
    const checking = form.querySelector('[data-incident-checking]');
    const follow = warning.querySelector('[data-incident-follow]');
    const shortcut = document.querySelector('[data-ticket-create-shortcut]');
    let controller;
    let generation = 0;
    let mode = 'create';

    const showMode = (nextMode) => {
        mode = nextMode;
        const duplicate = mode === 'duplicate';
        // A disabled fieldset also removes its required fields and attachment
        // from validation/submission. Keep their values if the user changes
        // the location or category and returns to the normal form.
        createFields.hidden = createFields.disabled = mode !== 'create';
        checking.hidden = mode !== 'checking';
        warning.hidden = follow.disabled = !duplicate;
        if (shortcut) shortcut.hidden = duplicate;
    };

    // Only the follow action is available for a known duplicate. Also prevent
    // accidental form submission while a new selection is being checked.
    form.addEventListener('submit', (event) => {
        if (mode === 'checking' ||
            (mode === 'duplicate' && event.submitter !== follow) ||
            (mode !== 'duplicate' && event.submitter === follow)) {
            event.preventDefault();
        }
    }, true);

    const check = async () => {
        const current = ++generation;
        if (controller) controller.abort();
        const values = new URLSearchParams();
        for (const name of ['category', 'building', 'location']) values.set(name, form.elements[name]?.value || '');
        if (!values.get('category') || !values.get('location')) {
            showMode('create');
            return;
        }

        showMode('checking');
        controller = new AbortController();
        const requestController = controller;
        const timeout = window.setTimeout(() => requestController.abort(), 8000);
        try {
            const response = await fetch(`${warning.dataset.checkUrl}?${values}`, {
                credentials: 'same-origin', signal: requestController.signal, headers: {'Accept': 'application/json'},
            });
            if (current !== generation) return;
            if (!response.ok) {
                showMode('create');
                return;
            }
            const result = await response.json();
            if (current !== generation) return;
            if (result.duplicate) {
                warning.querySelector('[data-incident-message]').textContent = `${result.message} (${result.code})`;
                showMode('duplicate');
            } else {
                showMode('create');
            }
        } catch (error) {
            // Never let a stale/aborted lookup overwrite the current selection.
            // If the lookup is unavailable, the authoritative POST still
            // prevents creation of an additional duplicate ticket.
            if (current === generation) showMode('create');
        } finally {
            window.clearTimeout(timeout);
        }
    };
    for (const name of ['category', 'building', 'location']) form.elements[name]?.addEventListener('change', check);
    window.addEventListener('pageshow', check);
    check();
});
