<?php
// Marks the navbar entry for the page currently being viewed, so the bar always shows where
// you are. Every page's navbar calls this on each of its links; the one that matches gets
// the .active class (styled in style.css) plus aria-current for screen readers.
//
// A link can claim more than one script: the detail pages are reached from the Endpoints
// Models Description list, so that entry stays lit while you are on one of them.
function navActive(...$pages)
{
    $current = basename($_SERVER['SCRIPT_NAME'] ?? '');
    return in_array($current, $pages, true)
        ? ' class="active" aria-current="page"'
        : '';
}
