// Expand the passage field from the search icon in the reader rail.
(function () {
    'use strict';

    document.addEventListener('DOMContentLoaded', function () {
        var search = document.querySelector('.rbt-dock__search');
        if (!search) return;

        var toggle = search.querySelector('.rbt-dock__search-toggle');
        var form = search.querySelector('.rbt-dock__search-form');
        var input = search.querySelector('#rbtReaderReference');
        var rail = search.closest('.rbt-dock__rail');
        var moreToggle = rail.querySelector('.rbt-dock__more-toggle');
        var moreContent = rail.querySelector('.rbt-dock__more-content');
        var placeholder = document.createComment('reader-search-position');
        form.parentNode.insertBefore(placeholder, form.nextSibling);

        function setMoreOpen(open, restoreFocus) {
            rail.classList.toggle('is-more-open', open);
            moreToggle.setAttribute('aria-expanded', open ? 'true' : 'false');
            if (restoreFocus && !open) moreToggle.focus();
        }

        function setOpen(open, restoreFocus) {
            if (open) {
                setMoreOpen(false, false);
                var bounds = toggle.getBoundingClientRect();
                var isMobile = window.matchMedia('(max-width: 600px)').matches;
                var railBounds = rail.getBoundingClientRect();
                document.body.appendChild(form);
                form.style.left = (isMobile ? railBounds.left : bounds.right + 10) + 'px';
                form.style.top = (isMobile
                    ? Math.max(8, railBounds.top - 54)
                    : bounds.top - 4) + 'px';
                form.style.width = (isMobile
                    ? railBounds.width
                    : Math.min(280, window.innerWidth - bounds.right - 38)) + 'px';
                form.classList.add('is-expanded');
                toggle.setAttribute('aria-expanded', 'true');
                input.tabIndex = 0;
                form.querySelector('.rbt-dock__search-submit').tabIndex = 0;
                input.focus();
            } else {
                form.classList.remove('is-expanded');
                form.style.removeProperty('left');
                form.style.removeProperty('top');
                form.style.removeProperty('width');
                toggle.setAttribute('aria-expanded', 'false');
                input.tabIndex = -1;
                form.querySelector('.rbt-dock__search-submit').tabIndex = -1;
                if (placeholder.parentNode) {
                    placeholder.parentNode.insertBefore(form, placeholder);
                }
                if (restoreFocus) toggle.focus();
            }
        }

        toggle.addEventListener('click', function () {
            setOpen(!form.classList.contains('is-expanded'), false);
        });

        moreToggle.addEventListener('click', function () {
            var open = !rail.classList.contains('is-more-open');
            if (open) setOpen(false, false);
            setMoreOpen(open, false);
        });

        document.addEventListener('click', function (event) {
            if (
                form.classList.contains('is-expanded') &&
                !form.contains(event.target) &&
                !toggle.contains(event.target)
            ) {
                setOpen(false, false);
            }
            if (
                rail.classList.contains('is-more-open') &&
                !moreContent.contains(event.target) &&
                !moreToggle.contains(event.target)
            ) {
                setMoreOpen(false, false);
            }
        });

        document.addEventListener('keydown', function (event) {
            var target = event.target;
            var isTyping = target && (
                target.tagName === 'INPUT' ||
                target.tagName === 'TEXTAREA' ||
                target.tagName === 'SELECT' ||
                target.isContentEditable
            );
            var isOpen = form.classList.contains('is-expanded');
            var isMoreOpen = rail.classList.contains('is-more-open');

            if (event.key === 'Escape' && isOpen) {
                setOpen(false, true);
            } else if (event.key === 'Escape' && isMoreOpen) {
                setMoreOpen(false, true);
            } else if (
                event.key === '/' &&
                !isOpen &&
                !event.metaKey &&
                !event.ctrlKey &&
                !event.altKey &&
                !isTyping
            ) {
                event.preventDefault();
                setOpen(true, false);
            }
        });
    });
})();
