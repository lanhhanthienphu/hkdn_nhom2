document.addEventListener("DOMContentLoaded", () => {
    const _ = window.gettext || ((s) => s);
    const picker = document.querySelector("[data-location-picker]");
    const dataNode = document.getElementById("ticket-location-options");
    if (!picker || !dataNode) return;

    const building = picker.querySelector("[data-building-select]");
    const room = picker.querySelector("[data-room-select]");
    if (!building || !room) return;

    const options = JSON.parse(dataNode.textContent);

    function updateRooms(selectedValue = "") {
        room.replaceChildren(new Option(_("Chọn phòng học"), ""));

        for (const item of options) {
            if (item.building_id === building.value) {
                room.add(new Option(
                    item.label,
                    item.value,
                    false,
                    item.value === selectedValue,
                ));
            }
        }

        room.disabled = !building.value;
    }

    updateRooms(room.value);

    building.addEventListener("change", () => {
        updateRooms();
    });
});