// Floating "back to top" / "back to bottom" buttons, injected on every page.
// They only appear when the page is actually scrollable (content taller than
// the viewport), and react to dynamic content changes (e.g. selecting models
// makes the comparison page grow).
document.addEventListener('DOMContentLoaded', function () {
    const container = document.createElement('div');
    container.className = 'scroll-buttons';
    container.innerHTML =
        '<button type="button" class="scroll-btn" id="scrollToTopBtn" title="Back to top" aria-label="Back to top">' +
            '<i class="fa-solid fa-chevron-up"></i>' +
        '</button>' +
        '<button type="button" class="scroll-btn" id="scrollToBottomBtn" title="Back to bottom" aria-label="Back to bottom">' +
            '<i class="fa-solid fa-chevron-down"></i>' +
        '</button>';
    document.body.appendChild(container);

    document.getElementById('scrollToTopBtn').addEventListener('click', function () {
        window.scrollTo({ top: 0, behavior: 'smooth' });
    });

    document.getElementById('scrollToBottomBtn').addEventListener('click', function () {
        window.scrollTo({ top: document.documentElement.scrollHeight, behavior: 'smooth' });
    });

    // Resting distance from the bottom of the viewport (matches the CSS).
    const BASE_BOTTOM = 20;
    const footer = document.querySelector('.site-footer');

    // The footer is position:fixed (locked to the viewport bottom on every
    // page). Reserve matching space at the end of the page so the footer never
    // hides the last bit of content, and keep the scroll buttons above it.
    function updatePosition() {
        let bottom = BASE_BOTTOM;
        if (footer) {
            const footerHeight = footer.offsetHeight;
            // Push the page content up by the footer's height.
            document.body.style.paddingBottom = footerHeight + 'px';
            // Keep the buttons resting just above the footer.
            bottom = BASE_BOTTOM + footerHeight;
        }
        container.style.bottom = bottom + 'px';
    }

    // Show the buttons only when the page can actually scroll.
    function updateVisibility() {
        const doc = document.documentElement;
        // Canonical "is the document scrollable" check: compare the full
        // content height against the visible height on the same element.
        const isScrollable = doc.scrollHeight > doc.clientHeight + 1;
        container.style.display = isScrollable ? 'flex' : 'none';
        updatePosition();
    }

    updateVisibility();

    // Re-check when the window is resized or the page is scrolled.
    window.addEventListener('resize', updateVisibility);
    window.addEventListener('scroll', updateVisibility, { passive: true });

    // Re-check after images/fonts finish loading, which can grow the page
    // height after DOMContentLoaded (notably the footer logos on the home page).
    window.addEventListener('load', updateVisibility);
    setTimeout(updateVisibility, 300);
    setTimeout(updateVisibility, 1000);

    // Re-check when the page content grows/shrinks dynamically
    // (e.g. selecting models expands the comparison page).
    if (typeof ResizeObserver !== 'undefined') {
        new ResizeObserver(updateVisibility).observe(document.body);
    }
});
