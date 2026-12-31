/**
 * Real-time Interlinear Word Editing
 * Allows inline editing of Greek interlinear English translations
 */
(function() {
    'use strict';

    console.log('[INTERLINEAR] Script loaded at', new Date().toISOString());

    // Track currently editing element
    let currentlyEditing = null;

    // Handle click on .eng spans to make them editable
    document.addEventListener('click', function(e) {
        const engSpan = e.target.closest('.eng');
        if (!engSpan) return;

        console.log('[INTERLINEAR] Clicked on .eng span:', {
            text: engSpan.textContent,
            strongs: engSpan.dataset.strongs,
            lemma: engSpan.dataset.lemma,
            contenteditable: engSpan.getAttribute('contenteditable')
        });

        // Don't re-activate if already editing this one
        if (currentlyEditing === engSpan) return;

        // Deactivate any other editing span
        if (currentlyEditing && currentlyEditing !== engSpan) {
            deactivateEditing(currentlyEditing);
        }

        // Activate editing on this span
        activateEditing(engSpan);
    });

    // Handle clicks outside to save
    document.addEventListener('click', function(e) {
        if (currentlyEditing && !e.target.closest('.eng') && !e.target.closest('.eng-scope')) {
            console.log('[INTERLINEAR] Click outside detected, saving...');
            saveAndDeactivate(currentlyEditing);
        }
    });

    // Handle Enter key to save, Escape to cancel
    document.addEventListener('keydown', function(e) {
        if (!currentlyEditing) return;

        if (e.key === 'Enter') {
            e.preventDefault();
            console.log('[INTERLINEAR] Enter pressed, saving...');
            saveAndDeactivate(currentlyEditing);
        } else if (e.key === 'Escape') {
            e.preventDefault();
            console.log('[INTERLINEAR] Escape pressed, canceling...');
            deactivateEditing(currentlyEditing);
        }
    });

    function activateEditing(span) {
        console.log('[INTERLINEAR] Activating editing for:', span.textContent);
        span.setAttribute('contenteditable', 'true');
        span.dataset.originalText = span.textContent.trim();
        currentlyEditing = span;
        
        // Focus and select text
        span.focus();
        const range = document.createRange();
        range.selectNodeContents(span);
        const sel = window.getSelection();
        sel.removeAllRanges();
        sel.addRange(range);
        showScopeChooser(span);
    }

    // "Every εὗρον" (the default) or "This word only". A word supplied from Westcott-Hort has
    // no place of its own (no data-token), so it is always edited with its form.
    function showScopeChooser(span) {
        removeScopeChooser(span);
        if (!span.dataset.token || !span.parentElement) return;

        const box = document.createElement('span');
        box.className = 'eng-scope';
        box.setAttribute('role', 'radiogroup');
        box.setAttribute('aria-label', 'Apply this gloss to');
        box.style.cssText = 'display:block;margin:4px 0;white-space:normal;';
        [['form', 'Every ' + span.dataset.lemma], ['word', 'This word only']].forEach(function(choice) {
            const button = document.createElement('button');
            button.type = 'button';
            button.dataset.scope = choice[0];
            button.textContent = choice[1];
            button.setAttribute('role', 'radio');
            button.style.cssText = 'display:block;width:100%;margin:2px 0;padding:3px 6px;border:1px solid #1565C0;' +
                'border-radius:4px;font-size:12px;line-height:1.3;text-align:left;cursor:pointer;';
            // Keep the caret in the gloss: the button only picks, Enter saves
            button.addEventListener('mousedown', function(e) { e.preventDefault(); });
            button.addEventListener('click', function() { setScope(span, box, choice[0]); });
            box.appendChild(button);
        });
        span.parentElement.insertBefore(box, span.nextSibling);
        setScope(span, box, 'form');
    }

    function setScope(span, box, scope) {
        span.dataset.scope = scope;
        box.querySelectorAll('button').forEach(function(button) {
            const on = button.dataset.scope === scope;
            button.setAttribute('aria-checked', on ? 'true' : 'false');
            button.style.background = on ? '#1565C0' : '#fff';
            button.style.color = on ? '#fff' : '#1565C0';
        });
    }

    function removeScopeChooser(span) {
        const box = span.parentElement && span.parentElement.querySelector('.eng-scope');
        if (box) box.remove();
    }

    function deactivateEditing(span) {
        removeScopeChooser(span);
        // Restore original text if not saved
        if (span.dataset.originalText) {
            span.textContent = span.dataset.originalText;
            delete span.dataset.originalText;
        }
        span.setAttribute('contenteditable', 'false');
        if (currentlyEditing === span) {
            currentlyEditing = null;
        }
    }

    function getCsrfToken() {
        const inputToken = document.querySelector('[name=csrfmiddlewaretoken]');
        if (inputToken && inputToken.value) {
            return inputToken.value;
        }

        const cookieMatch = document.cookie.match(/(^|;\s*)csrftoken=([^;]+)/);
        return cookieMatch ? decodeURIComponent(cookieMatch[2]) : '';
    }

    async function saveAndDeactivate(span) {
        if (span.dataset.saving === '1') {
            console.log('[INTERLINEAR] Save already in progress, skipping');
            return;
        }

        const newText = span.textContent.trim();
        const originalText = span.dataset.originalText;

        console.log('[INTERLINEAR] Saving:', {
            newText: newText,
            originalText: originalText,
            changed: newText !== originalText
        });

        // No change, just deactivate
        if (newText === originalText || !newText) {
            console.log('[INTERLINEAR] No changes detected, deactivating');
            deactivateEditing(span);
            return;
        }

        const strongs = span.dataset.strongs;
        const lemma = span.dataset.lemma;
        const token = span.dataset.token || '';
        const scope = token && span.dataset.scope === 'word' ? 'word' : 'form';

        console.log('[INTERLINEAR] Data attributes:', {
            strongs: strongs,
            lemma: lemma
        });

        if (!strongs || !lemma) {
            console.error('[INTERLINEAR] Missing data attributes!');
            showError(span, 'Missing data attributes');
            deactivateEditing(span);
            return;
        }

        // Show saving indicator
        span.dataset.saving = '1';
        span.dataset.pendingText = newText;
        span.setAttribute('contenteditable', 'false');
        removeScopeChooser(span);
        showSaving(span);

        try {
            const csrfToken = getCsrfToken();
            
            console.log('[INTERLINEAR] Making API call to /translate/api/update-interlinear-word/');
            
            const response = await fetch('/translate/api/update-interlinear-word/', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'X-CSRFToken': csrfToken
                },
                body: JSON.stringify({
                    strongs: strongs,
                    lemma: lemma,
                    token: token,
                    scope: scope,
                    new_english: span.dataset.pendingText || newText
                })
            });

            console.log('[INTERLINEAR] Response status:', response.status);

            const responseText = await response.text();
            let data = null;
            if (responseText) {
                try {
                    data = JSON.parse(responseText);
                } catch (parseError) {
                    console.error('[INTERLINEAR] Response is not JSON:', responseText);
                }
            }

            if (!response.ok) {
                const statusMessage = `Server error ${response.status}`;
                const errorMessage = (data && data.error) ? data.error : statusMessage;
                showError(span, errorMessage);
                delete span.dataset.saving;
                delete span.dataset.pendingText;
                deactivateEditing(span);
                return;
            }

            console.log('[INTERLINEAR] Response data:', data);

            if (data && data.success) {
                // Update successful
                showSuccess(span, parsingNote(data.parsings));
                delete span.dataset.originalText;
                delete span.dataset.saving;
                delete span.dataset.pendingText;
                
                // Update all other instances of this word on the page
                if (scope === 'form') {
                    updateAllInstances(strongs, lemma, newText, data.kept || []);
                }
                
                // Show cache clear notification
                if (data.cache_cleared) {
                    console.log('[INTERLINEAR] Cache cleared - page will show updated word on next load');
                }
                
                console.log('[INTERLINEAR] Update successful!');
            } else {
                // Update failed
                const errorMessage = (data && data.error) ? data.error : 'Update failed';
                console.error('[INTERLINEAR] Update failed:', errorMessage);
                showError(span, errorMessage);
                delete span.dataset.saving;
                delete span.dataset.pendingText;
                deactivateEditing(span);
            }
        } catch (error) {
            console.error('[INTERLINEAR] Network error:', error);
            showError(span, 'Network error: ' + error.message);
            delete span.dataset.saving;
            delete span.dataset.pendingText;
            deactivateEditing(span);
        }

        span.setAttribute('contenteditable', 'false');
        if (currentlyEditing === span) {
            currentlyEditing = null;
        }
    }

    function updateAllInstances(strongs, lemma, newText, kept) {
        // Find all .eng spans with matching strongs/lemma and update them, except words
        // that have a gloss of their own
        document.querySelectorAll('.eng').forEach(function(span) {
            if (span.dataset.strongs === strongs && span.dataset.lemma === lemma &&
                    kept.indexOf(span.dataset.token) === -1) {
                span.textContent = newText;
            }
        });
    }

    // The form has more than one parsing, so one gloss was just given to all of them
    function parsingNote(parsings) {
        if (!parsings || parsings.length < 2) return '';
        return 'Two-way form: also given to ' + parsings.map(function(p) {
            return p[0] + ' (' + p[1] + ')';
        }).join(', ') + '. Use "This word only" for the odd ones.';
    }

    function showSaving(span) {
        removeFeedback(span);
        appendFeedback(span, 'eng-save-indicator', 'Saving...', '#2196F3');
    }

    function showSuccess(span, note) {
        removeFeedback(span);
        appendFeedback(span, 'eng-save-indicator', note ? '✓ Saved. ' + note : '✓ Saved', note ? '#8A5A00' : '#2E7D32');

        setTimeout(function() {
            removeFeedback(span);
        }, note ? 9000 : 2000);
    }

    function showError(span, message) {
        removeFeedback(span);
        appendFeedback(span, 'eng-error-indicator', '✗ ' + message, '#B71C1C');

        setTimeout(function() {
            removeFeedback(span);
        }, 3000);
    }

    function removeFeedback(span) {
        const feedbackId = span.dataset.feedbackId;
        if (!feedbackId || !span.parentElement) {
            return;
        }

        const existing = span.parentElement.querySelector('[data-owner="' + feedbackId + '"]');
        if (existing) {
            existing.remove();
        }
    }

    function appendFeedback(span, className, text, background) {
        if (!span.parentElement) {
            return;
        }

        if (!span.dataset.feedbackId) {
            span.dataset.feedbackId = 'eng-feedback-' + Date.now() + '-' + Math.random().toString(16).slice(2);
        }

        const indicator = document.createElement('span');
        indicator.className = className;
        indicator.textContent = text;
        indicator.dataset.owner = span.dataset.feedbackId;
        indicator.style.marginLeft = '6px';
        indicator.style.padding = '2px 6px';
        indicator.style.borderRadius = '4px';
        indicator.style.background = background;
        indicator.style.color = '#fff';
        indicator.style.fontSize = '12px';
        indicator.style.verticalAlign = 'middle';

        span.parentElement.insertBefore(indicator, span.nextSibling);
    }

    console.log('[INTERLINEAR] Real-time editing initialized');
})();
