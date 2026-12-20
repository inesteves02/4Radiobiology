<?php
require_once __DIR__ . '/includes/nav_active.php'; // navActive() for the navbar
require_once 'includes/db.php';
require_once 'includes/glossary.php';   // reads the `glossary` table and groups it A to Z

$glossaryError = '';
$groups        = [];
try {
    $groups = glossaryGroups($pdo);
} catch (\PDOException $e) {
    // the page still renders (nav, footer) when the table has not been loaded yet
    $glossaryError = 'The glossary could not be loaded from the database.';
}

// every letter gets a button; the ones without terms stay greyed out, and the
// "#" bucket only shows up when something actually falls into it (α/β, γ50, ...)
$letters = str_split('ABCDEFGHIJKLMNOPQRSTUVWXYZ');
if (isset($groups[GLOSSARY_OTHER_KEY])) {
    $letters[] = GLOSSARY_OTHER_KEY;
}
?>
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8" />
    <title>4Radiobiology</title>
    <link rel="stylesheet" href="assets/css/style.css?v=<?php echo filemtime(__DIR__ . '/assets/css/style.css'); ?>">
    <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.5.0/css/all.min.css">
</head>
<body>
<header>
<div class="navbar">
    <a href="index.php"><img src="assets/images/4RBlogov3.png" alt="IBEB Logo" class="section-logo-navbar" />
    <a href="index.php"<?php echo navActive('index.php'); ?>> Home </a>
    <a href="models_available.php"<?php echo navActive('models_available.php', 'model_description.php', 'more_details.php'); ?>> Endpoints Models Description</a>
    <a href="design3.php"<?php echo navActive('design3.php'); ?>>Model Comparison</a>
    <a href="glossary.php"<?php echo navActive('glossary.php'); ?>> Glossary </a>
    <a href="useful_links.php"<?php echo navActive('useful_links.php'); ?>> Useful Links </a>
    <a href="index.php" class="site-title">4Radiobiology Library</a>


    </div>
</div>
</header>
<main class="page-main">
<h1>Glossary</h1>

<?php if ($glossaryError !== '') : ?>
    <p class="message error"><?php echo htmlspecialchars($glossaryError, ENT_QUOTES, 'UTF-8'); ?></p>
<?php elseif (!$groups) : ?>
    <p class="message">No glossary term found in the database.</p>
<?php else : ?>

<!-- Free-text filter over the list below: everything is already on the page, so
     the filtering is done client-side by assets/js/glossary.js (no reload). -->
<div class="site-search">
    <label class="site-visually-hidden" for="glossary-search">Search the glossary</label>
    <div class="site-search-field">
        <i class="fas fa-search site-search-icon" aria-hidden="true"></i>
        <input type="search" id="glossary-search" class="site-search-input" autocomplete="off"
               placeholder="Search a term or a definition..." aria-describedby="glossary-search-count" />
        <button type="button" class="site-search-clear" id="glossary-search-clear" hidden aria-label="Clear the search">
            <i class="fas fa-times" aria-hidden="true"></i>
        </button>
    </div>
    <p class="site-search-count" id="glossary-search-count" role="status" aria-live="polite" hidden></p>
</div>

<nav class="az-nav" aria-label="Jump to a letter of the glossary">
<?php foreach ($letters as $letter) :
        $label = htmlspecialchars($letter, ENT_QUOTES, 'UTF-8');
        if (isset($groups[$letter])) : ?>
        <a class="az-nav-item" href="#<?php echo glossaryAnchorId($letter); ?>"><?php echo $label; ?></a>
<?php   else : ?>
        <span class="az-nav-item az-nav-item-empty" aria-disabled="true"><?php echo $label; ?></span>
<?php   endif;
      endforeach; ?>
</nav>

<div class="az-list">
<?php foreach ($groups as $letter => $entries) : ?>
    <section class="az-panel" id="<?php echo glossaryAnchorId($letter); ?>">
        <h2 class="az-panel-heading"><?php echo htmlspecialchars($letter, ENT_QUOTES, 'UTF-8'); ?></h2>
        <dl class="az-entries">
<?php   foreach ($entries as $entry) :
            $definition = htmlspecialchars($entry['definition'], ENT_QUOTES, 'UTF-8');
            $readMore   = htmlspecialchars($entry['readMore'], ENT_QUOTES, 'UTF-8'); ?>
            <!-- a <div> grouping one <dt>/<dd> pair is valid inside a <dl>, and gives
                 the search a single element to hide for the whole entry -->
            <div class="az-entry">
                <dt class="az-term"><?php echo htmlspecialchars($entry['term'], ENT_QUOTES, 'UTF-8'); ?></dt>
                <dd class="az-definition">
                    <span class="az-definition-text"><?php echo $definition; ?></span>
<?php       if ($readMore !== '') : ?>
                    <span class="az-more" hidden> <?php echo $readMore; ?></span>
                    <button type="button" class="az-more-btn" aria-expanded="false">Read more <i class="fas fa-chevron-down"></i></button>
<?php       endif; ?>
                </dd>
            </div>
<?php   endforeach; ?>
        </dl>
        <a class="az-back-to-top" href="#top">Back to top <i class="fas fa-chevron-up"></i></a>
    </section>
<?php endforeach; ?>
</div>

<p class="site-no-results" id="glossary-no-results" hidden>No glossary term matches your search.</p>

<?php endif; ?>

</main>

<footer class="site-footer">
  <div class="footer-content">
        <div class="footer-email">
            <a href="mailto:4radiobiology@fc.ul.pt">Email us</a>
        </div>
        <div class="footer-logos">
            <a href="https://ibeb.ciencias.ulisboa.pt/en/home-2/" target="_blank" rel="noopener"><img src="assets/images/ibeb_footer.jpeg" alt="IBEB"></a>
            <a href="https://ciencias.ulisboa.pt/" target="_blank" rel="noopener"><img src="assets/images/ciencias_college_footer.png" alt="FCUL"></a>
            <a href="https://www.lasige.pt/" target="_blank" rel="noopener"><img src="assets/images/lasige_footer.png" alt="LASIGE"></a>
        </div>
        <div class="footer-copyright">
            <span>&copy; 4Radiobiology 2026</span>
        </div>
    </div>
</footer>

<script src="assets/js/site_search.js?v=<?php echo filemtime(__DIR__ . '/assets/js/site_search.js'); ?>" defer></script>
<script src="assets/js/site_search.js?v=<?php echo filemtime(__DIR__ . '/assets/js/site_search.js'); ?>" defer></script>
<script src="assets/js/glossary.js?v=<?php echo filemtime(__DIR__ . '/assets/js/glossary.js'); ?>" defer></script>
<script src="assets/js/scroll_buttons.js?v=3" defer></script>
</body>

</html>
