// Seat map: count the picked seats, stop at the member's limit and enable the "book" button.
document.addEventListener('DOMContentLoaded', function () {
    const form = document.getElementById('seatForm');
    const button = document.getElementById('bookBtn');
    if (!form || !button) {
        return;
    }
    const max = parseInt(form.dataset.max, 10) || 0;
    const count = document.getElementById('pickedCount');
    const list = document.getElementById('pickedList');
    const boxes = Array.from(form.querySelectorAll('.seat input:not([disabled])'));

    function update() {
        const picked = boxes.filter(function (box) { return box.checked; });
        count.textContent = picked.length;
        list.textContent = picked.length ? '(' + picked.map(function (box) { return box.value; }).join('، ') + ')' : '';
        button.disabled = picked.length === 0;
        boxes.forEach(function (box) {
            const blocked = !box.checked && picked.length >= max;
            box.closest('.seat').classList.toggle('blocked', blocked);
            box.closest('.seat').classList.toggle('picked', box.checked);
        });
    }
    boxes.forEach(function (box) {
        box.addEventListener('change', function () {
            const picked = boxes.filter(function (b) { return b.checked; }).length;
            if (box.checked && picked > max) {
                box.checked = false;
            }
            update();
        });
    });
    update();
});
