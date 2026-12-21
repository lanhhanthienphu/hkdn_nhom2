(() => {
    const root = document.querySelector("[data-chatbot]");
    if (!root) return;

    const find = (name) => root.querySelector("[data-chatbot-" + name + "]");
    const launcher = find("toggle");
    const panel = find("panel");
    const scroll = find("scroll");
    const welcome = find("welcome");
    const messages = find("messages");
    const typing = find("typing");
    const status = find("status");
    const errorBox = find("error");
    const errorText = find("error-text");
    const retry = find("retry");
    const clear = find("clear");
    const form = find("form");
    const input = find("input");
    const submit = form.querySelector("button[type=submit]");
    const csrfToken = form.querySelector("[name=csrfmiddlewaretoken]").value;
    const touchScreen = window.matchMedia("(pointer: coarse)");
    const openers = Array.from(document.querySelectorAll("[data-chatbot-open]"));
    const storageKey = "helpdesk:chat:v2:" + root.dataset.chatUser;
    const TURN_LIMIT = 8;

    let opener = launcher;
    let pending = false;
    let failed = "";
    const conversation = readConversation();

    function internalUrl(value) {
        if (typeof value !== "string" || !value.startsWith("/")) return "";
        try {
            const url = new URL(value, window.location.origin);
            return url.origin === window.location.origin ? url.pathname + url.search : "";
        } catch {
            return "";
        }
    }

    function readLinks(entries, key, limit) {
        if (!Array.isArray(entries)) return [];
        const links = [];
        for (const entry of entries.slice(0, limit)) {
            const url = internalUrl(entry?.url);
            const label = entry?.[key];
            // An administrator manages requests rather than reporting them.
            if (root.dataset.adminTicketCreateUrl && url.split("?")[0] === root.dataset.adminTicketCreateUrl) continue;
            if (url && typeof label === "string" && label.trim()) {
                links.push({ [key]: label.trim().slice(0, 200), url });
            }
        }
        return links;
    }

    function readReply(value) {
        if (typeof value?.answer !== "string" || !value.answer.trim()) return null;
        return {
            cloud: value.cloud === true,
            answer: value.answer.trim().slice(0, 2400),
            articles: readLinks(value.articles, "title", 3),
            actions: readLinks(value.actions, "label", 2),
            follow_up: typeof value.follow_up === "string" ? value.follow_up.trim().slice(0, 80) : "",
        };
    }

    function readConversation() {
        try {
            const saved = JSON.parse(sessionStorage.getItem(storageKey));
            if (!Array.isArray(saved)) return [];
            const turns = [];
            for (const turn of saved.slice(-TURN_LIMIT)) {
                const reply = readReply(turn?.reply);
                if (reply && typeof turn.question === "string" && turn.question.trim()) {
                    turns.push({ question: turn.question.trim().slice(0, input.maxLength), reply });
                }
            }
            return turns;
        } catch {
            return [];
        }
    }

    function saveConversation() {
        try {
            sessionStorage.setItem(storageKey, JSON.stringify(conversation));
        } catch {
            // Browsers that block storage can still use chat on the current page.
        }
    }

    function scrollToLatest() {
        scroll.scrollTop = scroll.scrollHeight;
    }

    function focusChat() {
        const target = touchScreen.matches ? panel : input;
        target.focus({ preventScroll: true });
    }

    function setOpen(open, trigger = launcher) {
        if (open) opener = trigger;
        panel.hidden = !open;
        root.classList.toggle("is-open", open);
        for (const button of [launcher, ...openers]) {
            button.setAttribute("aria-expanded", String(open));
        }
        launcher.setAttribute("aria-label", open ? "Đóng trợ lý Helpdesk" : "Mở trợ lý Helpdesk");
        if (open) {
            updateComposer();
            focusChat();
            scrollToLatest();
        } else {
            const target = opener.getClientRects().length ? opener : launcher;
            target.focus({ preventScroll: true });
        }
    }

    function appendText(container, text) {
        for (const paragraph of text.split(/\r?\n\s*\r?\n/)) {
            const lines = paragraph.trim().split(/\r?\n/);
            const steps = lines.map((line) => line.match(/^\s*\d+[.)]\s+(.+)$/));
            if (steps.every(Boolean)) {
                const list = document.createElement("ol");
                for (const step of steps) {
                    const item = document.createElement("li");
                    item.textContent = step[1];
                    list.append(item);
                }
                container.append(list);
            } else {
                const body = document.createElement("p");
                body.textContent = paragraph;
                container.append(body);
            }
        }
    }

    function appendLinks(container, entries, key, heading) {
        if (!entries.length) return;
        const group = document.createElement("div");
        group.className = "chatbot-message-links";
        if (heading) {
            const label = document.createElement("strong");
            label.textContent = heading;
            group.append(label);
        }
        for (const entry of entries) {
            const link = document.createElement("a");
            const label = document.createElement("span");
            const arrow = document.createElement("span");
            link.href = entry.url;
            label.textContent = entry[key];
            arrow.textContent = "→";
            arrow.setAttribute("aria-hidden", "true");
            if (!heading) link.className = "chatbot-action";
            link.append(label, arrow);
            group.append(link);
        }
        container.append(group);
    }

    function appendTurn(question, reply, showFollowUp = true) {
        const turn = document.createElement("div");
        turn.className = reply ? "chatbot-turn" : "chatbot-turn chatbot-turn-user";
        const author = document.createElement("span");
        author.className = "chatbot-turn-author";
        author.textContent = reply ? (reply.cloud ? "Cloudflare AI" : "Helpdesk · Hướng dẫn có sẵn") : "Bạn";
        const bubble = document.createElement("div");
        bubble.className = "chatbot-message";
        turn.append(author, bubble);
        if (reply) {
            appendText(bubble, reply.answer);
            appendLinks(bubble, reply.articles, "title", "Bài hướng dẫn liên quan");
            appendLinks(bubble, reply.actions, "label", "");
            if (showFollowUp && reply.follow_up) {
                const followUp = document.createElement("button");
                followUp.type = "button";
                followUp.className = "chatbot-follow-up";
                followUp.dataset.chatbotPrompt = reply.follow_up;
                followUp.textContent = reply.follow_up;
                turn.append(followUp);
            }
        } else {
            bubble.textContent = question;
        }
        messages.append(turn);
        return turn;
    }

    function updateComposer() {
        input.style.height = "auto";
        input.style.height = Math.min(input.scrollHeight, 96) + "px";
        submit.disabled = pending || !input.value.trim();
        clear.disabled = pending;
    }

    async function ask(value) {
        const question = value.trim().slice(0, input.maxLength);
        if (!question || pending) return;

        const active = document.activeElement;
        if (active === submit || active?.closest("[data-chatbot-prompt], [data-chatbot-retry]")) {
            focusChat();
        }
        welcome.hidden = true;
        errorBox.hidden = true;
        messages.querySelector("[data-chatbot-prompt]")?.remove();
        if (failed !== question) appendTurn(question);
        if (input.value.trim() === question) input.value = "";
        failed = "";
        pending = true;
        typing.hidden = false;
        status.textContent = "Đang tìm hướng dẫn phù hợp.";
        updateComposer();
        scrollToLatest();

        const history = conversation.slice(-3).flatMap((turn) => [
            { role: "user", content: turn.question },
            { role: "assistant", content: turn.reply.answer },
        ]);
        const controller = new AbortController();
        const timeout = window.setTimeout(() => controller.abort(), 24000);
        try {
            const response = await fetch(root.dataset.chatUrl, {
                method: "POST",
                credentials: "same-origin",
                signal: controller.signal,
                headers: { "Content-Type": "application/json", "X-CSRFToken": csrfToken },
                body: JSON.stringify({ message: question, history }),
            });

            if (response.status === 401 || response.status === 403) {
                throw new Error("Hãy tải lại trang và đăng nhập để tiếp tục.");
            }
            if (!response.ok) throw new Error("Chưa nhận được phản hồi. Bạn có thể thử lại.");

            const reply = readReply(await response.json().catch(() => null));
            if (!reply) throw new Error("Chưa nhận được phản hồi. Bạn có thể thử lại.");

            conversation.push({ question, reply });
            if (conversation.length > TURN_LIMIT) conversation.shift();
            saveConversation();
            typing.hidden = true;
            const turn = appendTurn(null, reply);
            if (turn.offsetHeight > scroll.clientHeight - 24) {
                scroll.scrollTop += turn.getBoundingClientRect().top - scroll.getBoundingClientRect().top - 12;
            } else {
                scrollToLatest();
            }
            status.textContent = "";
        } catch (error) {
            failed = question;
            const message = error instanceof TypeError || error.name === "AbortError"
                ? "Kết nối gián đoạn. Bạn có thể gửi lại câu hỏi."
                : error.message;
            errorText.textContent = message;
            status.textContent = message;
            errorBox.hidden = false;
        } finally {
            window.clearTimeout(timeout);
            pending = false;
            typing.hidden = true;
            updateComposer();
        }
    }

    for (const trigger of openers) {
        trigger.setAttribute("aria-controls", panel.id);
        trigger.setAttribute("aria-haspopup", "dialog");
        trigger.setAttribute("aria-expanded", "false");
        trigger.addEventListener("click", (event) => {
            event.preventDefault();
            if (trigger.id === "askNetwork" && input.value.trim() && input.value !== trigger.dataset.chatbotPrompt) {
                if (!window.confirm("Thay nội dung đang soạn bằng kết quả đo mới?")) return;
                input.value = "";
            }
            if (trigger.dataset.chatbotPrompt && !input.value.trim()) {
                input.value = trigger.dataset.chatbotPrompt;
                updateComposer();
            }
            const sidebar = trigger.closest("#sidebar.show");
            const menu = sidebar && window.bootstrap?.Offcanvas?.getInstance(sidebar);
            if (menu) {
                sidebar.addEventListener(
                    "hidden.bs.offcanvas",
                    () => window.requestAnimationFrame(() => setOpen(true, trigger)),
                    { once: true },
                );
                menu.hide();
            } else {
                setOpen(true, trigger);
            }
        });
    }

    launcher.addEventListener("click", () => setOpen(panel.hidden));
    find("close").addEventListener("click", () => setOpen(false));
    retry.addEventListener("click", () => ask(failed));

    clear.addEventListener("click", () => {
        conversation.length = 0;
        saveConversation();
        messages.replaceChildren();
        welcome.hidden = false;
        errorBox.hidden = true;
        failed = "";
        input.value = "";
        status.textContent = "Đã bắt đầu cuộc trò chuyện mới.";
        updateComposer();
        scroll.scrollTop = 0;
        focusChat();
    });

    root.addEventListener("click", (event) => {
        const prompt = event.target.closest("[data-chatbot-prompt]");
        if (prompt) ask(prompt.dataset.chatbotPrompt);
    });

    form.addEventListener("submit", (event) => {
        event.preventDefault();
        ask(input.value);
    });

    input.addEventListener("input", updateComposer);
    input.addEventListener("keydown", (event) => {
        if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
            event.preventDefault();
            if (!submit.disabled) form.requestSubmit();
        }
    });

    root.addEventListener("keydown", (event) => {
        if (event.key === "Escape" && !event.isComposing && !panel.hidden) {
            event.preventDefault();
            setOpen(false);
        }
    });

    welcome.hidden = conversation.length > 0;
    conversation.forEach((turn, index) => {
        appendTurn(turn.question);
        appendTurn(null, turn.reply, index === conversation.length - 1);
    });
    updateComposer();
})();
