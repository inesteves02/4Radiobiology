<?php require_once __DIR__ . '/includes/nav_active.php'; /* navActive() for the navbar */ ?>
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8" />
    <title>4Radiobiology</title>
    <link rel="stylesheet" href="assets/css/style.css?v=<?php echo filemtime(__DIR__ . '/assets/css/style.css'); ?>">
    <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.5.0/css/all.min.css">

</head>
<body>
<script src="assets/js/site_search.js?v=<?php echo filemtime(__DIR__ . '/assets/js/site_search.js'); ?>" defer></script>
<script src="assets/js/index.js?v=<?php echo filemtime(__DIR__ . '/assets/js/index.js'); ?>" defer></script>
<header> 
<div class="navbar"> 
    <a href="index.php"><img src="assets/images/4RBlogov3.png" alt="IBEB Logo" class="section-logo-navbar" />
    <a href="index.php"<?php echo navActive('index.php'); ?>> Home </a> 
    <a href="models_available.php"<?php echo navActive('models_available.php', 'model_description.php', 'more_details.php'); ?>>Endpoints Models Description</a>
    <a href="design3.php"<?php echo navActive('design3.php'); ?>>Model Comparison</a>
    <a href="glossary.php"<?php echo navActive('glossary.php'); ?>> Glossary </a>
    <a href="useful_links.php"<?php echo navActive('useful_links.php'); ?>> Useful Links </a>
    <a href="index.php" class="site-title">4Radiobiology Library</a>

    </div>
</div> 
</header>
<main class="page-main">
<section class="page-intro">
<h1>Summary</h1>
<p> 
Tumour Control Probability (TCP) models are mathematical models that estimate the likelihood of achieving tumour control while Normal Tissue Complication Probability (NTCP) models estimate the probability of inducing damage to healthy tissues after therapy, in this framework, after Radiation Therapy (RT). Dose-response models may be used in RT treatment planning to select and optimise the dose distribution that produces the best balance between maximising tumour control and minimising the risk of damaging organs at risk.
</p>

<p>
TCP & NTCP models incorporate dosimetry and biological parameters to estimate the probability of tumour control or radiation-induced complications in normal tissues, respectively. The main parameters include the total radiation dose, the dose per fraction, overall treatment time, the 3D spatial dose distribution, and the functional characteristics of the irradiated organ. TCP & NCTP models are thus a mathematical method of converting the 3D-dose distribution or Dose Volume Histograms (DVHs), into a quantitative estimate of plan quality, thereby providing to the medical team with a tool for comparing and optimising RT treatment plans in much more informative way than simple dose limits. 
</p>


<p >
The relationship between dose and tumour control or complication probability follows a sigmoid curve with values ranging from 0 to 1 (or equivalently from 0% to 100%). An NTCP close to 0 indicates a very low probability of radiation-induced toxicity, whereas an NTCP approaching 1 suggests that a complication is highly likely. At low doses, the probability of injury remains very small. As the dose increases and approaches D50, the probability increases rapidly. Beyond this region, further dose increases have little additional effect because most patients are already predicted to develop the complication.
</p>

<p>
Dose-response models are tissues and treatment dependent and are typically derived from clinical outcome data. Several TCP & NTCP models have been proposed over the years, each based on different biological assumptions and mathematical approaches. The simplest models assume that all patients are equally radiosensitive, without accounting for individual clinical factors such as age, smoking status, concurrent chemotherapy, genetic predisposition or pre-existing disease. New models are being published that include some of these features. However, all models today describe dose-response relationships at the population level rather than predicting the outcome for a specific individual.
</p>
</section>


<section class="content-panel">
<h2 class="section-heading">Endpoint Description Links</h2>

<div class="endpoint-links">
    <ul>
        <li><a href="https://safetyprofiler-ctep.nci.nih.gov/safety-profiler/index.html" target="_blank" rel="noopener noreferrer">CTEP Safety Profiler</a></li>
        <li><a href="https://www.ctcae-cloud.com/ctcae6" target="_blank" rel="noopener noreferrer">CTCAE v6 Cloud</a></li>
    </ul>
</div>
</section>

<!-- search bar + models list share one white box, so the search field no longer
     floats on its own above the list -->
<section class="content-panel">
<h2 class="section-heading">Models Descriptions</h2>

<!-- same search bar as the glossary: see the shared rules in assets/css/style.css
     and the shared behaviour in assets/js/site_search.js -->
<div class="site-search">
    <label class="site-visually-hidden" for="search-model">Search the models</label>
    <div class="site-search-field">
        <i class="fas fa-search site-search-icon" aria-hidden="true"></i>
        <input type="search" id="search-model" class="site-search-input" autocomplete="off"
               placeholder="Search a model..." aria-describedby="search-model-count" />
        <button type="button" class="site-search-clear" id="search-model-clear" hidden aria-label="Clear the search">
            <i class="fas fa-times" aria-hidden="true"></i>
        </button>
    </div>
    <p class="site-search-count" id="search-model-count" role="status" aria-live="polite" hidden></p>
</div>


<?php
require_once 'includes/db.php';
require_once 'includes/model_descriptions.php';   // short + long texts of every model
$debug = false ; 

function debugMessage($msg){
    global $debug; 
    if($debug){
        echo($msg); 
    }
}

//list only the models actually used by the imported data (studiedmodel),
//so the page stays aligned with the database content after each import
$sql = "SELECT DISTINCT rm.*
        FROM ref_model rm
        JOIN studiedmodel sm ON sm.idRefModel = rm.idRefModel
        WHERE rm.nameModel <> 'No Model'
        ORDER BY rm.nameModel ASC";
$stmt = $pdo->query($sql);
$models = $stmt->fetchAll();
// Lyman, LKB, gLKB and Seriality first, the others alphabetically
usort($models, function ($a, $b) { return compareModelNames($a['nameModel'], $b['nameModel']); });
$existingModels = [];

if ($models) {
    echo '<ul class="models-list">';
    foreach ($models as $model) {

        $modelName = $model['nameModel']; 
        $displayName = modelDisplayName($modelName);

        if (!in_array($model['nameModel'], $existingModels)) {
            $existingModels[] = $modelName; 

            echo '<li class="model-item">';
            echo '<div class="model-header">';
            echo '<strong>' . htmlspecialchars($displayName) . '</strong>';
            echo '<span class="toggle-icon"> More <i class="fas fa-chevron-down"></i></span>';

            // echo '<button class="toggle-button"> More <i class="fas fa-chevron-down"></i></button>';
            echo '</div>';

            echo '<div class="model-details" style="display: none;">';
            echo '<ul class="param-list">';

            // parameters shown on a single line : Parameters : X, Y, Z
            $paramParts = [];
            for ($i = 1; $i <= 5; $i++) {
                $rawParamName = $model["parameter{$i}Name"] ?? '';
                $rawParamUnit = $model["parameter{$i}Unit"] ?? '';

                // show DB parameter names in mathematical notation (g -> γ, D50 -> D₅₀, italic variables)
                $mathParamNames = ['g' => 'γ', 'D50' => 'D₅₀', 'm' => '𝑚', 'n' => '𝑛', 'k' => '𝑘', 's' => '𝑠'];
                if (isset($mathParamNames[trim($rawParamName)])) {
                    $rawParamName = $mathParamNames[trim($rawParamName)];
                }

                $paramName = htmlspecialchars($rawParamName);
                $paramUnit = htmlspecialchars($rawParamUnit);

                if ($paramName && strtolower($paramName) !== 'null') {
                    $part = "<span class=\"param-name\">$paramName</span>";
                    if ($paramUnit && strtolower($paramUnit) !== 'nounity') {
                        $part .= "<span class=\"param-unit\"> ($paramUnit)</span>";
                    }
                    $paramParts[] = $part;
                }
            }
            echo "<li> <span class=\"param-label\">Parameters :</span> " . ($paramParts ? implode(', ', $paramParts) : "<span style= 'font-style: italic;'> In development </span>") . "</li>";
            // description : short text taken from includes/model_descriptions.php, plus a
            // "More details" button towards the full text when that model has one
            $desc = modelDescription($modelName);
            echo "<li> <span class=\"param-label\">Description :</span> ";
            if ($desc && $desc['short'] !== '') {
                echo '<span class="model-short-desc">' . $desc['short'] . '</span>';
            } else {
                echo "<span style= 'font-style: italic;'> In development </span>";
            }
            if ($desc && $desc['long'] !== '') {
                echo ' <a class="more-details-btn" href="model_description.php?model=' . urlencode($modelName) . '">More details <i class="fas fa-arrow-right"></i></a>';
            }
            echo "</li>";
            // references : the database reference plus every reference listed in the
            // model description, i.e. the same set as the References box of the details page
            $referenceItems = modelReferenceItems($model, $desc);
            echo "<li><span class=\"param-label\">References :</span>";
            if ($referenceItems) {
                echo '<ul class="model-refs">';
                foreach ($referenceItems as $referenceItem) {
                    echo '<li>' . $referenceItem . '</li>';
                }
                echo '</ul>';
            } else {
                echo " <span style='font-style: italic;'> In development </span>";
            }
            echo "</li>";
            echo '</ul>';
            echo '</div>'; 
            echo '</li>';
        }
        else{
            debugMessage("<p class='error'>❌ Model '" . htmlspecialchars($model['nameModel']) . "' already in the database.</p>");
        }
    }
    echo '</ul>';


} else {
    echo '<p>No model found in the database.</p>';
}

?>
<p class="site-no-results" id="models-no-results" hidden>No model matches your search.</p>
</section>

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
