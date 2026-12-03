// Shared behaviour for every page:
//   - live marquee clock in the navbar (Cairo time)
//   - the mobile menu button
//   - sections with class "reveal" fade in when they scroll into view
//   - light / dark theme toggle (starts with the device theme, remembers the user's choice)
//   - toasts (flash messages) close by themselves or with the × button
//   - forms with data-confirm="message" ask in a dialog before submitting
//     (data-confirm-notes="label" adds a text box that fills the form's "notes" field)
//   - buttons with data-toggle-password="id" show/hide a password field
//   - fields with data-counter="id" show a live "n / max" counter
//   - forms with data-validate show an Arabic message under each invalid field
document.addEventListener('DOMContentLoaded', function () {
    setupClock();
    setupThemeToggle();
    setupToasts();
    setupConfirmForms();
    setupPasswordToggles();
    setupCounters();
    setupValidation();
    setupHeaderShadow();
    setupNavToggle();
    setupReveal();
});

function setupClock() {
    const time = document.getElementById('clockTime');
    const day = document.getElementById('clockDate');
    if (!time) {
        return;
    }
    let timeFormat, dateFormat;
    try {
        timeFormat = new Intl.DateTimeFormat('ar-EG', { timeZone: 'Africa/Cairo', hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: true });
        dateFormat = new Intl.DateTimeFormat('ar-EG', { timeZone: 'Africa/Cairo', weekday: 'long', day: 'numeric', month: 'long' });
    } catch (e) {
        timeFormat = new Intl.DateTimeFormat('ar-EG', { hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: true });
        dateFormat = new Intl.DateTimeFormat('ar-EG', { weekday: 'long', day: 'numeric', month: 'long' });
    }
    function tick() {
        const now = new Date();
        time.textContent = timeFormat.format(now);
        if (day) {
            day.textContent = dateFormat.format(now);
        }
    }
    tick();
    setInterval(tick, 1000);
}

function setupThemeToggle() {
    const button = document.getElementById('themeToggle');
    const root = document.documentElement;
    const media = window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : null;

    function saved() {
        try { return localStorage.getItem('theme'); } catch (e) { return null; }
    }
    function apply(theme) {
        root.setAttribute('data-theme', theme);
        if (button) {
            const dark = theme === 'dark';
            button.querySelector('i').className = dark ? 'fas fa-sun' : 'fas fa-moon';
            button.setAttribute('aria-pressed', dark ? 'true' : 'false');
            button.title = dark ? 'الوضع النهاري' : 'الوضع الليلي';
        }
    }
    apply(root.getAttribute('data-theme') || 'light');

    if (button) {
        button.addEventListener('click', function () {
            const next = root.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
            apply(next);
            try { localStorage.setItem('theme', next); } catch (e) {}
        });
    }
    // Follow the device theme while the user hasn't picked one.
    if (media && media.addEventListener) {
        media.addEventListener('change', function (event) {
            if (saved() !== 'light' && saved() !== 'dark') {
                apply(event.matches ? 'dark' : 'light');
            }
        });
    }
}

function setupToasts() {
    document.querySelectorAll('.toast-c').forEach(function (toast, index) {
        function close() {
            toast.classList.add('leaving');
            setTimeout(function () { toast.remove(); }, 220);
        }
        toast.querySelector('.toast-close').addEventListener('click', close);
        if (!toast.classList.contains('toast-error')) {
            setTimeout(close, 5500 + index * 600);
        }
    });
}

function setupConfirmForms() {
    const element = document.getElementById('confirmModal');
    if (!element) {
        return;
    }
    const modal = new bootstrap.Modal(element);
    const text = document.getElementById('confirmText');
    const ok = document.getElementById('confirmOk');
    const notesBox = document.getElementById('confirmNotesBox');
    const notesLabel = document.getElementById('confirmNotesLabel');
    const notes = document.getElementById('confirmNotes');
    let pending = null;

    document.addEventListener('submit', function (event) {
        const form = event.target;
        if (!form.matches('form[data-confirm]') || form.dataset.confirmed === 'yes') {
            return;
        }
        event.preventDefault();
        pending = form;
        text.textContent = form.dataset.confirm;
        ok.textContent = form.dataset.confirmLabel || 'تأكيد';
        ok.className = 'btn ' + (form.dataset.confirmStyle || 'btn-danger');
        ok.disabled = false;
        notesBox.hidden = !form.dataset.confirmNotes;
        notesLabel.textContent = form.dataset.confirmNotes || '';
        notes.value = '';
        modal.show();
        if (form.dataset.confirmNotes) {
            element.addEventListener('shown.bs.modal', function () { notes.focus(); }, { once: true });
        }
    });

    ok.addEventListener('click', function () {
        if (!pending) {
            return;
        }
        ok.disabled = true;
        if (pending.elements.notes) {
            pending.elements.notes.value = notes.value;
        }
        pending.dataset.confirmed = 'yes';
        pending.submit();
    });
}

function setupPasswordToggles() {
    document.querySelectorAll('[data-toggle-password]').forEach(function (button) {
        const field = document.getElementById(button.dataset.togglePassword);
        button.addEventListener('click', function () {
            const show = field.type === 'password';
            field.type = show ? 'text' : 'password';
            button.querySelector('i').className = show ? 'far fa-eye-slash' : 'far fa-eye';
            button.setAttribute('aria-label', show ? 'إخفاء كلمة المرور' : 'إظهار كلمة المرور');
        });
    });
}

function setupCounters() {
    document.querySelectorAll('[data-counter]').forEach(function (field) {
        const output = document.getElementById(field.dataset.counter);
        const max = field.getAttribute('maxlength');
        const update = function () { output.textContent = field.value.length + (max ? ' / ' + max : ''); };
        field.addEventListener('input', update);
        update();
    });
}

// Uses the browser's own rules (required, minlength, pattern…) but shows Arabic messages.
// The server checks everything again.
function setupValidation() {
    const MESSAGES = {
        valueMissing: 'الحقل ده مطلوب.',
        typeMismatch: 'القيمة مش صحيحة.',
        patternMismatch: 'الصيغة مش صحيحة.',
        tooShort: 'النص أقصر من المطلوب.',
        rangeUnderflow: 'القيمة أقل من المسموح.',
        rangeOverflow: 'القيمة أكبر من المسموح.'
    };

    function check(field) {
        let message = '';
        if (!field.validity.valid) {
            const key = Object.keys(MESSAGES).find(function (k) { return field.validity[k]; });
            message = field.dataset.msg || MESSAGES[key] || 'القيمة مش صحيحة.';
        }
        const holder = field.closest('[data-field]') || field.parentElement;
        let note = holder.querySelector('.invalid-msg');
        if (message) {
            if (!note) {
                note = document.createElement('div');
                note.className = 'invalid-msg';
                holder.appendChild(note);
            }
            note.textContent = message;
            field.classList.add('is-invalid');
        } else {
            if (note) {
                note.remove();
            }
            field.classList.remove('is-invalid');
        }
        return !message;
    }

    document.querySelectorAll('form[data-validate]').forEach(function (form) {
        form.setAttribute('novalidate', '');
        const fields = form.querySelectorAll('input, select, textarea');
        fields.forEach(function (field) {
            field.addEventListener('input', function () {
                if (field.classList.contains('is-invalid')) {
                    check(field);
                }
            });
            field.addEventListener('blur', function () {
                if (field.value) {
                    check(field);
                }
            });
        });
        form.addEventListener('submit', function (event) {
            let firstBad = null;
            fields.forEach(function (field) {
                if (field.type !== 'hidden' && !check(field) && !firstBad) {
                    firstBad = field;
                }
            });
            if (firstBad) {
                event.preventDefault();
                event.stopImmediatePropagation();
                firstBad.focus();
            }
        }, true);
    });
}

function setupHeaderShadow() {
    const header = document.getElementById('siteHeader');
    if (!header) {
        return;
    }
    const update = function () { header.classList.toggle('scrolled', window.scrollY > 10); };
    window.addEventListener('scroll', update, { passive: true });
    update();
}

function setupNavToggle() {
    const button = document.getElementById('navToggle');
    const menu = document.getElementById('mainNav');
    if (!button || !menu) {
        return;
    }
    button.addEventListener('click', function () {
        const open = menu.classList.toggle('show');
        button.setAttribute('aria-expanded', open ? 'true' : 'false');
        button.querySelector('i').className = open ? 'fas fa-times' : 'fas fa-bars';
    });
}

function setupReveal() {
    const items = document.querySelectorAll('.reveal');
    if (!('IntersectionObserver' in window)) {
        items.forEach(function (item) { item.classList.add('in'); });
        return;
    }
    const observer = new IntersectionObserver(function (entries) {
        entries.forEach(function (entry) {
            if (entry.isIntersecting) {
                entry.target.classList.add('in');
                observer.unobserve(entry.target);
            }
        });
    }, { threshold: 0.12 });
    items.forEach(function (item) { observer.observe(item); });
}
