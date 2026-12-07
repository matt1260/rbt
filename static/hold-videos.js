/*
 * Editor pages: keep verse videos still unless the pointer is on one.
 *
 * Verse HTML stores every video as <video autoplay muted loop>. The editors show that HTML
 * as it is (the verse, its notes, the whole chapter beside it), so each video decoded its
 * full-size MP4 in a loop for as long as the page stayed open; a verse with several signs
 * (Genesis 1:2) plus its chapter kept the browser busy. The public pages handle this in
 * media-modal.js by dropping the autoplay attribute, but here that would change the HTML the
 * editor saves, so this script only ever calls pause() and play(): the markup is untouched.
 *
 * A video plays while the pointer is over it. Videos inside [data-videos-play] (the media
 * dialog's preview) or the image pop-up (.pp-modal) play normally.
 */
(function () {
    'use strict';

    var hovered = new WeakSet();

    function exempt(video) {
        return !!video.closest('[data-videos-play], .pp-modal');
    }

    function hold(video) {
        if (exempt(video) || hovered.has(video) || video.paused) return;
        video.pause();
    }

    function holdAll() {
        var videos = document.querySelectorAll('video');
        for (var i = 0; i < videos.length; i++) hold(videos[i]);
    }

    // Capture phase: 'play' doesn't bubble. Catches autoplay of videos added later (a verse
    // re-rendered after a save, an inserted video, the chapter panel refreshed).
    document.addEventListener('play', function (event) {
        if (event.target && event.target.tagName === 'VIDEO') hold(event.target);
    }, true);

    document.addEventListener('mouseover', function (event) {
        var video = event.target && event.target.closest && event.target.closest('video');
        if (!video || exempt(video) || hovered.has(video)) return;
        hovered.add(video);
        var p = video.play();
        if (p && p.catch) p.catch(function () {});
    });

    document.addEventListener('mouseout', function (event) {
        var video = event.target && event.target.closest && event.target.closest('video');
        if (!video || !hovered.has(video)) return;
        if (event.relatedTarget && video.contains(event.relatedTarget)) return;
        hovered.delete(video);
        hold(video);
    });

    holdAll();
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', holdAll);
})();
