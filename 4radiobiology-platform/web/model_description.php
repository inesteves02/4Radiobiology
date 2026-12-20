<?php
require_once __DIR__ . '/includes/nav_active.php'; // navActive() for the navbar
require_once 'includes/db.php';
require_once 'includes/model_descriptions.php';

// Full description page for one model. Reached from the "More details" button of
// models_available.php with ?model=<nameModel>. All the text displayed here comes
// from includes/model_descriptions.php ; the parameters and the reference are read
// from the database so they always match the Models Descriptions list.

$requested = isset($_GET['model']) ? trim((string)$_GET['model']) : '';

// same list as models_available.php: only the models actually used by the data
$sql = "SELECT DISTINCT rm.*
        FROM ref_model rm
        JOIN studiedmodel sm ON sm.idRefModel = rm.idRefModel
        WHERE rm.nameModel <> 'No Model'
        ORDER BY rm.nameModel ASC";
$models = $pdo->query($sql)->fetchAll();

// keep one row per model name (the list page does the same)
$uniqueModels = [];
foreach ($models as $m) {
    $n = $m['nameModel'];
    if ($n !== null && $n !== '' && !isset($uniqueModels[$n])) {
        $uniqueModels[$n] = $m;
    }
}
// Lyman, LKB, gLKB and Seriality first, the others alphabetically
uksort($uniqueModels, 'compareModelNames');

// find the requested model, ignoring case / dash differences
$model = null;
foreach ($uniqueModels as $name => $row) {
    if (modelDescriptionKey($name) === modelDescriptionKey($requested)) {
        $model = $row;
        break;
    }
}

$modelName = $model['nameModel'] ?? $requested;
$displayName = modelDisplayName($modelName);
$desc      = modelDescription($modelName);

/** Parameters of a model, formatted exactly like on the Models Descriptions list. */
function paramParts(array $model): array {
    $mathParamNames = ['g' => 'γ', 'D50' => 'D₅₀', 'm' => '𝑚', 'n' => '𝑛', 'k' => '𝑘', 's' => '𝑠'];
    if (in_array(modelDescriptionKey($model['nameModel'] ?? ''), ['lyman', 'lkb', 'glkb'], true)) {
        $mathParamNames['D50'] = 'TD₅₀';
    }
    $parts = [];
    for ($i = 1; $i <= 5; $i++) {
        $rawName = trim((string)($model["parameter{$i}Name"] ?? ''));
        $rawUnit = trim((string)($model["parameter{$i}Unit"] ?? ''));
        if ($rawName === '' || strtolower($rawName) === 'null') continue;

        $name = htmlspecialchars($mathParamNames[$rawName] ?? $rawName);
        $part = '<span class="param-name">' . $name . '</span>';
        if ($rawUnit !== '' && strtolower($rawUnit) !== 'nounity') {
            $part .= '<span class="param-unit"> (' . htmlspecialchars($rawUnit) . ')</span>';
        }
        $parts[] = $part;
    }
    return $parts;
}
?>
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8" />
    <title><?= htmlspecialchars($modelName !== '' ? $modelName : 'Model description') ?> - 4Radiobiology</title>
    <link rel="stylesheet" href="assets/css/style.css?v=<?php echo filemtime(__DIR__ . '/assets/css/style.css'); ?>">
    <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.5.0/css/all.min.css">

    <!-- MathJax renders the LaTeX formulas written in includes/model_descriptions.php
         (\[ ... \] for a formula on its own line, \( ... \) inside a sentence) -->
    <script>
      window.MathJax = {
        tex: {
          inlineMath:  [['\\(', '\\)']],
          displayMath: [['\\[', '\\]'], ['$$', '$$']]
        },
        options: { skipHtmlTags: ['script', 'noscript', 'style', 'textarea', 'pre'] }
      };
    </script>
    <script id="MathJax-script" async src="https://cdnjs.cloudflare.com/ajax/libs/mathjax/3.2.2/es5/tex-mml-chtml.js"></script>
</head>
<body>
<header>
  <div class="navbar">
    <a href="index.php"><img src="assets/images/4RBlogov3.png" alt="IBEB Logo" class="section-logo-navbar" /></a>
    <a href="index.php"<?php echo navActive('index.php'); ?>> Home </a>
    <a href="models_available.php"<?php echo navActive('models_available.php', 'model_description.php', 'more_details.php'); ?>>Endpoints Models Description</a>
    <a href="design3.php"<?php echo navActive('design3.php'); ?>>Model Comparison</a>
    <a href="glossary.php"<?php echo navActive('glossary.php'); ?>> Glossary </a>
    <a href="useful_links.php"<?php echo navActive('useful_links.php'); ?>> Useful Links </a>
    <a href="index.php" class="site-title">4Radiobiology Library</a>
  </div>
</header>

<main class="page-main model-description-main">

    <a class="back-link" href="models_available.php"><i class="fas fa-arrow-left"></i> Back to the models list</a>

<?php if ($model === null): ?>
    <h1><?= $requested === '' ? 'Model description' : htmlspecialchars($requested) ?></h1>
    <p class="model-desc-empty">This model is not in the list of models available in the database.</p>
<?php else: ?>
    <h1><?= htmlspecialchars($displayName) ?></h1>

    <div class="model-desc-layout">

        <article class="model-desc-body">
        <?php if ($desc && $desc['long'] !== ''): ?>
            <?= $desc['long'] ?>
        <?php else: ?>
            <p class="model-desc-empty">The detailed description of this model is still in development.</p>
        <?php endif; ?>
        </article>

        <aside class="model-desc-side">
            <section class="model-desc-card">
                <h2>Parameters</h2>
                <?php $parts = paramParts($model); ?>
                <p><?= $parts ? implode(', ', $parts) : '<span class="model-desc-empty">In development</span>' ?></p>
            </section>

            <section class="model-desc-card">
                <h2>References</h2>
                <?php
                // database reference + the ones written in the description, exactly the
                // same list that models_available.php shows in the collapsed view
                $referenceItems = modelReferenceItems($model, $desc);
                ?>
                <?php if ($referenceItems): ?>
                    <ul class="model-desc-refs">
                    <?php foreach ($referenceItems as $referenceItem): ?>
                        <li><?= $referenceItem ?></li>
                    <?php endforeach; ?>
                    </ul>
                <?php else: ?>
                    <p class="model-desc-empty">In development</p>
                <?php endif; ?>
            </section>

            <section class="model-desc-card">
                <h2>Other models</h2>
                <ul class="model-desc-nav">
                <?php foreach ($uniqueModels as $name => $row): ?>
                    <?php if ($name === $modelName) continue; ?>
                    <?php $other = modelDescription($name); ?>
                    <li>
                    <?php if ($other && $other['long'] !== ''): ?>
                        <a href="model_description.php?model=<?= urlencode($name) ?>"><?= htmlspecialchars($name) ?></a>
                    <?php else: ?>
                        <span class="model-desc-nav-disabled" title="Description in development"><?= htmlspecialchars($name) ?></span>
                    <?php endif; ?>
                    </li>
                <?php endforeach; ?>
                </ul>
            </section>
        </aside>

    </div>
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

<script src="assets/js/scroll_buttons.js?v=3" defer></script>
</body>
</html>
