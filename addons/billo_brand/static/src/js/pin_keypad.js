/** Keypad of the Billo PIN page: fills the hidden input and the dots. */
(function () {
    "use strict";
    function setup() {
        const form = document.querySelector(".billo-pin__form");
        if (!form) {
            return;
        }
        const input = form.querySelector(".billo-pin__input");
        const dots = form.querySelectorAll(".billo-pin__dot");
        const render = () => {
            input.value = input.value.replace(/\D/g, "").slice(0, 6);
            dots.forEach((dot, i) => dot.classList.toggle("billo-pin__dot--filled", i < input.value.length));
        };
        form.addEventListener("click", (ev) => {
            const key = ev.target.closest(".billo-pin__key");
            if (!key || key.type === "submit" || input.disabled) {
                return;
            }
            if (key.dataset.action === "back") {
                input.value = input.value.slice(0, -1);
            } else if (key.dataset.digit && input.value.length < 6) {
                input.value += key.dataset.digit;
            }
            render();
            input.focus({ preventScroll: true });
        });
        input.addEventListener("input", render);
        form.addEventListener("submit", (ev) => {
            if (input.value.length !== 6) {
                ev.preventDefault();
                form.classList.remove("billo-pin__form--shake");
                void form.offsetWidth;
                form.classList.add("billo-pin__form--shake");
            }
        });
        render();
    }
    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", setup);
    } else {
        setup();
    }
})();
