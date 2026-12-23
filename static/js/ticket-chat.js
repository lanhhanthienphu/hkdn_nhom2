(function () {
    'use strict';

    var root = document.querySelector('[data-ticket-chat]');
    if (!root) return;

    var t = typeof window.gettext === 'function' ? window.gettext : function (s) { return s; };

    var messagesUrl = root.getAttribute('data-messages-url');
    var markReadUrl = root.getAttribute('data-mark-read-url');
    var isClosed = root.getAttribute('data-ticket-closed') === 'true';

    var openButtons = document.querySelectorAll('[data-ticket-chat-open]');
    var closeButton = root.querySelector('[data-ticket-chat-close]');
    var backdrop = document.querySelector('[data-ticket-chat-backdrop]');
    var bodyEl = root.querySelector('[data-ticket-chat-body]');
    var listEl = root.querySelector('[data-ticket-chat-messages]');
    var emptyEl = root.querySelector('[data-ticket-chat-empty]');
    var formEl = root.querySelector('[data-ticket-chat-form]');
    var inputEl = root.querySelector('[data-ticket-chat-input]');
    var sendBtn = root.querySelector('[data-ticket-chat-send]');
    var errorEl = root.querySelector('[data-ticket-chat-error]');
    var badges = document.querySelectorAll('[data-ticket-chat-badge]');
    var toastEl = document.querySelector('[data-ticket-chat-toast]');
    var toastTextEl = document.querySelector('[data-ticket-chat-toast-text]');
    var closedBannerEl = root.querySelector('[data-ticket-chat-closed-banner]');

    var lastMessageId = 0;
    var renderedIds = new Set();
    var isOpen = false;
    var isFetching = false;
    var pollTimer = null;

    function getCsrfToken() {
        var tokenInput = formEl ? formEl.querySelector('input[name="csrfmiddlewaretoken"]') : null;
        if (tokenInput && tokenInput.value) return tokenInput.value;
        var match = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
        return match ? decodeURIComponent(match[1]) : '';
    }

    function updateBadges(count) {
        badges.forEach(function (badge) {
            if (count > 0) {
                badge.textContent = count > 99 ? '99+' : String(count);
                badge.hidden = false;
            } else {
                badge.textContent = '0';
                badge.hidden = true;
            }
        });
    }

    function showError(message) {
        if (!errorEl) return;
        if (message) {
            errorEl.textContent = message;
            errorEl.hidden = false;
        } else {
            errorEl.textContent = '';
            errorEl.hidden = true;
        }
    }

    function showToast(senderName, text) {
        if (!toastEl || !toastTextEl) return;
        toastTextEl.textContent = senderName + ': ' + text;
        toastEl.hidden = false;
        window.clearTimeout(showToast._timer);
        showToast._timer = window.setTimeout(function () {
            toastEl.hidden = true;
        }, 5000);
    }

    function createMessageElement(msg) {
        var item = document.createElement('div');
        item.className = 'ticket-chat-msg ' + (msg.is_mine ? 'is-mine' : 'is-other');
        item.setAttribute('data-message-id', String(msg.id));

        var avatar = document.createElement('span');
        avatar.className = 'ticket-chat-msg-avatar';
        avatar.setAttribute('aria-hidden', 'true');
        avatar.textContent = msg.sender_initials || '?';

        var contentWrap = document.createElement('div');
        contentWrap.className = 'ticket-chat-msg-content';

        var meta = document.createElement('div');
        meta.className = 'ticket-chat-msg-meta';

        var senderStrong = document.createElement('strong');
        senderStrong.textContent = msg.sender_name || '';
        meta.appendChild(senderStrong);

        var roleBadge = document.createElement('span');
        roleBadge.className = 'ticket-chat-msg-role';
        roleBadge.textContent = msg.sender_role_label || '';
        meta.appendChild(roleBadge);

        var timeEl = document.createElement('time');
        timeEl.dateTime = msg.created_at_iso || '';
        timeEl.textContent = msg.created_at_display || '';
        meta.appendChild(timeEl);

        var bubble = document.createElement('div');
        bubble.className = 'ticket-chat-msg-bubble';
        bubble.textContent = msg.content || '';

        contentWrap.appendChild(meta);
        contentWrap.appendChild(bubble);
        item.appendChild(avatar);
        item.appendChild(contentWrap);
        return item;
    }

    function appendMessages(msgs, notifyIncoming) {
        if (!Array.isArray(msgs) || msgs.length === 0) return;

        var addedCount = 0;
        var lastIncoming = null;
        msgs.forEach(function (msg) {
            if (renderedIds.has(msg.id)) return;
            renderedIds.add(msg.id);
            listEl.appendChild(createMessageElement(msg));
            addedCount += 1;
            if (msg.id > lastMessageId) {
                lastMessageId = msg.id;
            }
            if (!msg.is_mine) {
                lastIncoming = msg;
            }
        });

        if (addedCount > 0) {
            if (emptyEl) emptyEl.hidden = true;
            if (isOpen && bodyEl) {
                bodyEl.scrollTop = bodyEl.scrollHeight;
            } else if (notifyIncoming && lastIncoming) {
                showToast(lastIncoming.sender_name, lastIncoming.content);
            }
        }
    }

    function syncClosedState(closed) {
        isClosed = Boolean(closed);
        if (closedBannerEl) closedBannerEl.hidden = !isClosed;
        if (formEl) formEl.hidden = isClosed;
    }

    function fetchMessages(options) {
        if (!messagesUrl || isFetching) return Promise.resolve();
        isFetching = true;
        var initialLoad = options && options.initial;
        var url = messagesUrl + '?after_id=' + encodeURIComponent(lastMessageId);
        if (isOpen) {
            url += '&mark_read=1';
        }

        return fetch(url, {
            method: 'GET',
            credentials: 'same-origin',
            headers: { 'Accept': 'application/json' },
        })
            .then(function (res) {
                if (!res.ok) {
                    return res.json().catch(function () { return {}; }).then(function (data) {
                        throw new Error(data.error || t('Không thể tải tin nhắn.'));
                    });
                }
                return res.json();
            })
            .then(function (data) {
                syncClosedState(data.is_closed);
                appendMessages(data.messages || [], !initialLoad);
                if (typeof data.last_message_id === 'number' && data.last_message_id > lastMessageId) {
                    lastMessageId = data.last_message_id;
                }
                updateBadges(isOpen ? 0 : (data.unread_count || 0));
                if (emptyEl) {
                    emptyEl.hidden = renderedIds.size > 0;
                }
            })
            .catch(function (err) {
                if (isOpen) showError(err.message);
            })
            .finally(function () {
                isFetching = false;
            });
    }

    function markRead() {
        if (!markReadUrl) return;
        fetch(markReadUrl, {
            method: 'POST',
            credentials: 'same-origin',
            headers: {
                'X-CSRFToken': getCsrfToken(),
                'Accept': 'application/json',
            },
        }).then(function (res) {
            if (res.ok) updateBadges(0);
        }).catch(function () {});
    }

    function openDrawer() {
        isOpen = true;
        root.hidden = false;
        if (backdrop) backdrop.hidden = false;
        if (toastEl) toastEl.hidden = true;
        showError('');
        fetchMessages({ initial: renderedIds.size === 0 }).then(function () {
            markRead();
            if (bodyEl) bodyEl.scrollTop = bodyEl.scrollHeight;
        });
        if (inputEl && !isClosed) {
            inputEl.focus();
        }
        startPolling(4000);
    }

    function closeDrawer() {
        isOpen = false;
        root.hidden = true;
        if (backdrop) backdrop.hidden = true;
        startPolling(10000);
    }

    function startPolling(intervalMs) {
        window.clearInterval(pollTimer);
        pollTimer = window.setInterval(function () {
            if (document.hidden) return;
            fetchMessages({ initial: false });
        }, intervalMs);
    }

    openButtons.forEach(function (btn) {
        btn.addEventListener('click', openDrawer);
    });

    if (closeButton) closeButton.addEventListener('click', closeDrawer);
    if (backdrop) backdrop.addEventListener('click', closeDrawer);
    if (toastEl) toastEl.addEventListener('click', openDrawer);

    document.addEventListener('keydown', function (event) {
        if (event.key === 'Escape' && isOpen) {
            closeDrawer();
        }
    });

    if (inputEl && formEl) {
        inputEl.addEventListener('keydown', function (event) {
            if (event.key === 'Enter' && !event.shiftKey) {
                event.preventDefault();
                formEl.requestSubmit();
            }
        });

        formEl.addEventListener('submit', function (event) {
            event.preventDefault();
            if (isClosed) return;
            var content = inputEl.value.trim();
            if (!content) {
                showError(t('Vui lòng nhập nội dung tin nhắn.'));
                return;
            }
            showError('');
            if (sendBtn) sendBtn.disabled = true;

            fetch(messagesUrl, {
                method: 'POST',
                credentials: 'same-origin',
                headers: {
                    'Content-Type': 'application/json',
                    'X-CSRFToken': getCsrfToken(),
                    'Accept': 'application/json',
                },
                body: JSON.stringify({ content: content }),
            })
                .then(function (res) {
                    return res.json().catch(function () { return {}; }).then(function (data) {
                        if (!res.ok) {
                            throw new Error(data.error || t('Không thể gửi tin nhắn.'));
                        }
                        return data;
                    });
                })
                .then(function (data) {
                    inputEl.value = '';
                    if (data.message) {
                        appendMessages([data.message], false);
                    }
                    updateBadges(0);
                })
                .catch(function (err) {
                    showError(err.message);
                })
                .finally(function () {
                    if (sendBtn) sendBtn.disabled = false;
                    inputEl.focus();
                });
        });
    }

    // Initial background sync + gentle polling for unread badge & notifications
    fetchMessages({ initial: true });
    startPolling(10000);
})();
