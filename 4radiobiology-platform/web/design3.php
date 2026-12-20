<?php
require_once __DIR__ . '/includes/nav_active.php'; // navActive() for the navbar
require_once 'includes/db.php';
?> 
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
  <title>4Radiobiology</title>
  <link rel="stylesheet" href="assets/css/style_design3.css?v=<?php echo filemtime(__DIR__ . '/assets/css/style_design3.css'); ?>">
  <link rel="stylesheet" href="assets/css/style.css?v=<?php echo filemtime(__DIR__ . '/assets/css/style.css'); ?>">
  <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.5.0/css/all.min.css">
</head> 
<!-- <script src="assets/js/index.js" defer></script>  TODO à savoir ce que je fais de cette ligne -->  
<script src="assets/js/filter_results.js?v=<?php echo filemtime(__DIR__ . '/assets/js/filter_results.js'); ?>" defer></script>
<script src="assets/js/abbreviations.js?v=<?php echo filemtime(__DIR__ . '/assets/js/abbreviations.js'); ?>" defer></script>
<!-- <script src="https://cdn.jsdelivr.net/npm/chart.js/dist/chart.umd.js"></script> -->
<!-- <script src="assets/js/chart.js"></script> -->
<script src="https://cdn.jsdelivr.net/npm/chart.js@3.9.1"></script>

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
<main> 

<div class="filterbar">
    <div class="filterdown">
        
        <button class="filterbtn"> Type
            <i class="fa fa-caret-down"></i>
        </button> 

        <div class="typeorgan"> 
            <?php
            $stmt = $pdo->prepare("
                SELECT DISTINCT s.type
                FROM structure s
                JOIN studiedmodel sm ON sm.idStructure = s.idStructure
                WHERE s.type IS NOT NULL AND s.type <> ''
                ORDER BY s.type ASC
            ");
            $stmt->execute(); 
            while($row = $stmt->fetch()){
                $type = htmlspecialchars($row['type']);
                echo "<div class='type-item'>";
                echo "<input type='radio' class = 'filter-typeorgan' id='$type' name='option' value='$type'>";
                echo "<label for='$type'> $type</label><br>";
                echo "</div>";
            }
            ?> 
        </div>
    </div> 

    <div class="filterdown">
        <button class="filterbtn"> Model
            <i class="fa fa-caret-down"></i>
        </button> 

        <div class="typemodel"> 
            <?php 
                $stmt = $pdo->prepare("
                    SELECT DISTINCT rm.nameModel
                    FROM ref_model rm
                    JOIN studiedmodel sm ON rm.idRefModel = sm.idRefModel
                    JOIN structure s ON sm.idStructure = s.idStructure
                    JOIN ref_structure rs ON s.idRefStructure = rs.idRefStructure
                    WHERE rm.nameModel <> 'No Model'
                    ORDER BY rm.nameModel ASC
                ");
                $stmt->execute();
                while($row=$stmt->fetch()){
                    $type = htmlspecialchars($row['nameModel']);
                    echo "<div class='model-item'>";
                    echo "<input type='checkbox' class = 'filter-typemodel'  id='$type' name='$type' value='$type'>";
                    echo "<label for='$type'> $type</label><br>"; 
                    echo "</div>";

                }   


                // faceted-search dataset : one row per studied model x tumor combination.
                // used client side to keep every filter bidirectional (only offer values
                // that still have data given the other active filters).
                $stmt = $pdo->prepare("
                    SELECT
                        s.type           AS type,
                        rm.nameModel     AS model,
                        rs.nameStructure AS organ,
                        rtu.typeTumor    AS grp,
                        e.severity       AS severity,
                        e.nameEndpoint   AS endpoint,
                        rmo.modality     AS modality,
                        refp.nameAuthor  AS author
                    FROM studiedmodel sm
                    LEFT JOIN ref_model rm     ON sm.idRefModel = rm.idRefModel
                    LEFT JOIN structure s      ON sm.idStructure = s.idStructure
                    LEFT JOIN ref_structure rs ON rs.idRefStructure = s.idRefStructure
                    LEFT JOIN ref_endpoint e   ON sm.idEndpoint = e.idEndpoint
                    LEFT JOIN treatmentplan tp ON tp.idEndpoint = sm.idEndpoint
                    LEFT JOIN tumor t          ON t.idTumor = tp.idTumor
                    LEFT JOIN ref_tumor rtu    ON rtu.idRefTumor = t.idRefTumor
                    LEFT JOIN ref_modality rmo ON rmo.idRefModality = tp.idRefModality
                    LEFT JOIN reference_pub refp ON refp.idReference = sm.idReference
                ");
                $stmt->execute();
                $facetRecords = [];
                while($row = $stmt->fetch(PDO::FETCH_ASSOC)) {
                    $facetRecords[] = [
                        'type'     => $row['type'],
                        'model'    => $row['model'],
                        'organ'    => $row['organ'],
                        'grp'      => ($row['grp'] !== null && $row['grp'] !== '') ? $row['grp'] : null,
                        'severity' => ($row['severity'] !== null && $row['severity'] !== '') ? (string)$row['severity'] : null,
                        'endpoint' => ($row['endpoint'] !== null && $row['endpoint'] !== '') ? $row['endpoint'] : null,
                        'modality' => ($row['modality'] !== null && $row['modality'] !== '') ? $row['modality'] : null,
                        'author'   => ($row['author'] !== null && $row['author'] !== '') ? $row['author'] : null,
                    ];
                }
            ?>

            <script>
            // faceted dataset : lets every filter only offer values that still have data
                const facetRecords = <?php echo json_encode($facetRecords, JSON_HEX_TAG | JSON_HEX_AMP | JSON_HEX_APOS | JSON_HEX_QUOT); ?>;
            </script>

        </div>
    </div> 

    <div class="filterdown">
        <button class="filterbtn"> Group
            <i class="fa fa-caret-down"></i>
        </button>
        <div class="nametumor">
            <?php
            // tumor types are linked to models through treatmentplan -> tumor -> ref_tumor
            $stmt = $pdo->prepare("
                SELECT DISTINCT rtu.typeTumor
                FROM ref_tumor rtu
                JOIN tumor t ON t.idRefTumor = rtu.idRefTumor
                JOIN treatmentplan tp ON tp.idTumor = t.idTumor
                JOIN studiedmodel sm ON sm.idEndpoint = tp.idEndpoint
                WHERE rtu.typeTumor IS NOT NULL AND rtu.typeTumor <> ''
                ORDER BY rtu.typeTumor ASC
            ");
            $stmt->execute();
            while($row = $stmt->fetch()){
                $tumor = htmlspecialchars($row['typeTumor']);
                echo "<div class='tumor-item'>";
                echo " <input type='checkbox' class = 'filter-nametumor'  id='tumor-$tumor' name='$tumor' value='$tumor'>";
                echo "<label for='tumor-$tumor'> $tumor </label> <br>";
                echo "</div>";

            }
            ?>
        </div>
    </div>

    <div class="filterdown">
        <button class="filterbtn"> Organ/Structure
            <i class="fa fa-caret-down"></i>
        </button>
        <div class="nameorgan">
            <?php
            // list every structure (OAR + Target); the bidirectional faceting in
            // filter_results.js restricts these to the selected Type (e.g. Type=OAR
            // only leaves OAR structures visible, Type=Target only Target ones)
            $stmt = $pdo->prepare("SELECT DISTINCT nameStructure from ref_structure WHERE nameStructure IS NOT NULL AND nameStructure <> '' ORDER BY nameStructure ASC");
            $stmt->execute();
            while($row = $stmt->fetch()){
                $type = htmlspecialchars($row['nameStructure']);
                echo "<div class='organ-item'>";
                echo " <input type='checkbox' class = 'filter-nameorgan'  id='$type' name='$type' value='$type'>";
                echo "<label for='$type'> $type </label> <br>";
                echo "</div>";

            }
            ?>
        </div>
    </div>

    <div class="filterdown">
        <button class="filterbtn"> Endpoint
            <i class="fa fa-caret-down"></i>
        </button>
        <div class="nameendpoint">
            <?php
            // endpoint names come from ref_endpoint, only keep the ones actually used by a studied model
            $stmt = $pdo->prepare("
                SELECT DISTINCT e.nameEndpoint
                FROM ref_endpoint e
                JOIN studiedmodel sm ON sm.idEndpoint = e.idEndpoint
                WHERE e.nameEndpoint IS NOT NULL AND e.nameEndpoint <> ''
                ORDER BY e.nameEndpoint ASC
            ");
            $stmt->execute();
            while($row = $stmt->fetch()){
                $endpoint = htmlspecialchars($row['nameEndpoint']);
                echo "<div class='endpoint-item'>";
                echo " <input type='checkbox' class = 'filter-nameendpoint'  id='endpoint-$endpoint' name='$endpoint' value='$endpoint'>";
                echo "<label for='endpoint-$endpoint'> $endpoint </label> <br>";
                echo "</div>";

            }
            ?>
        </div>
    </div>

    <div class="filterdown">
        <button class="filterbtn"> Severity
            <i class="fa fa-caret-down"></i>
        </button>
        <div class="nameseverity">
            <?php
            // fixed grade buckets. Matching to the raw severity strings stored in
            // ref_endpoint.severity is done client-side (filter_results.js): selecting a
            // number matches any severity that includes that grade (e.g. "1 2 3"), and
            // "Others" matches severities with no numeric grade (e.g. "NR"). See gradesForSeverity().
            $severityOptions = ['1', '2', '3', '4', '5', 'Others'];
            foreach ($severityOptions as $severity) {
                $sv = htmlspecialchars($severity);
                $label = ($severity === 'Others') ? 'Others' : "Grade $sv";
                echo "<div class='severity-item'>";
                echo " <input type='checkbox' class = 'filter-severity'  id='severity-$sv' name='severity-$sv' value='$sv'>";
                echo "<label for='severity-$sv'> $label </label> <br>";
                echo "</div>";
            }
            ?>
        </div>
    </div>

    <div class="filterdown">
        <button class="filterbtn"> Modality
            <i class="fa fa-caret-down"></i>
        </button>
        <div class="namemodality">
            <?php
            // modality is linked to models through treatmentplan -> ref_modality;
            // a row can combine several modalities ("Photons Electrons"), so split
            // them into individual options and match with a contains filter
            $stmt = $pdo->prepare("
                SELECT DISTINCT rmo.modality
                FROM ref_modality rmo
                JOIN treatmentplan tp ON tp.idRefModality = rmo.idRefModality
                JOIN studiedmodel sm ON sm.idEndpoint = tp.idEndpoint
                WHERE rmo.modality IS NOT NULL AND rmo.modality <> ''
            ");
            $stmt->execute();
            $modalityOptions = [];
            while($row = $stmt->fetch()){
                foreach (preg_split('/[\s,]+/', trim($row['modality'])) as $token) {
                    if ($token !== '') $modalityOptions[$token] = true;
                }
            }
            $modalityOptions = array_keys($modalityOptions);
            sort($modalityOptions);
            foreach($modalityOptions as $modalityOption){
                $modality = htmlspecialchars($modalityOption);
                echo "<div class='modality-item'>";
                echo " <input type='checkbox' class = 'filter-modality'  id='modality-$modality' name='$modality' value='$modality'>";
                echo "<label for='modality-$modality'> $modality </label> <br>";
                echo "</div>";
            }
            ?>
        </div>
    </div>

    <div class="filterdown">
        <button class="filterbtn"> Author
            <i class="fa fa-caret-down"></i>
        </button>
        <div class="nameauthor">
            <?php
            // authors come from reference_pub, only keep the ones actually used by a studied model
            $stmt = $pdo->prepare("
                SELECT DISTINCT refp.nameAuthor
                FROM reference_pub refp
                JOIN studiedmodel sm ON sm.idReference = refp.idReference
                WHERE refp.nameAuthor IS NOT NULL AND refp.nameAuthor <> ''
                ORDER BY refp.nameAuthor ASC
            ");
            $stmt->execute();
            while($row = $stmt->fetch()){
                $author = htmlspecialchars($row['nameAuthor']);
                echo "<div class='author-item'>";
                echo " <input type='checkbox' class = 'filter-nameauthor'  id='author-$author' name='$author' value='$author'>";
                echo "<label for='author-$author'> $author </label> <br>";
                echo "</div>";

            }
            ?>
        </div>
    </div>

    <div class="filterdown filterdown-right">
    <button class="filterbtn" id="changeViewBtn"> Switch To Parameters View </button>
    </div>

    </div>
</div>

<div class="active-filters" id="active-filters">
    <div class="active-filters-chips" id="active-filters-chips"></div>
    <button type="button" class="select-all-filters" id="select-all-filters">Select all filters</button>
    <button type="button" class="clear-all-filters" id="clear-all-filters" style="display:none;">Clear all filters</button>
</div>

<div class="hint-box" id="hint-box">
    <p>Please select the models and/or organs you wish to compare or display.</p>
</div>
<div class="table-container">

<table class="query" id="query"> 
    <thead> 
        <tr> 
                
        </tr> 
    </thead>

    <tbody>
    <tr>
    </tr>
</tbody>
</table> 
</div> 

<button id="comparativeButton"> Visualize Models </button>
<button id="exportSelectedBtn"> Export Selected (CSV) </button>

<div id="tabs-container"> 
<div class="tabs">
    <div class="tab active" data-tab="plot">Plot</div>
    <div class="tab" data-tab="followup">Endpoint Assessment</div>
    <div class="tab" data-tab="quality"> Model Quality </div>
    <div class="tab" data-tab="patientgroup">Patient Group</div>
    <div class="tab" data-tab="tumor">Tumor</div>
    <div class="tab" data-tab="imaging"> Imaging</div>
    <div class="tab" data-tab="prescription">Prescription</div>
    <div class="tab" data-tab="treatment">Treatment</div>
    <div class="tab" data-tab="technicalinfo"> TPS</div>
    <div class="tab" data-tab="dosedistribution"> Dose Distribution</div>
    <div class="tab" data-tab="references"> References </div>



    <!-- adding other tabs if needed -->
  </div>

  <div class="tab-content" id="treatment">
        
    <table class="tab-treatment" id="tab-treatment"> 
        <thead> 
            <tr> 
                    
            </tr> 
        </thead>

        <tbody>
            <tr>
            </tr>
        </tbody>
        </table> 

  </div>

  <div class = "tab-content active" id="plot"> 
    <div id="modelList" style="margin-bottom: 10px;"></div>

    <!-- shows/hides the shaded confidence band drawn around every curve -->
    <div class="plot-controls">
        <label class="ci-toggle">
            <input type="checkbox" id="toggle-ci" checked>
            Show confidence intervals
        </label>
    </div>

    <div class="chart-container">
        <canvas id="myChart"></canvas>
    </div>    
    
</div> 

  
    <div class="tab-content" id="followup">
    
    <table class="tab-followup" id="tab-followup"> 
        <thead> 
            <tr> 
                    
            </tr> 
        </thead>

        <tbody>
            <tr>
            </tr>
        </tbody>
        </table> 

  </div>


  <div class="tab-content" id="prescription">
    
    <table class="tab-prescription" id="tab-prescription"> 
        <thead> 
            <tr> 
                    
            </tr> 
        </thead>

        <tbody>
            <tr>
            </tr>
        </tbody>

        </table> 

  </div>



  <div class="tab-content" id="tumor">
    
    <table class="tab-tumor" id="tab-tumor"> 
        <thead> 
            <tr> 
                    
            </tr> 
        </thead>

        <tbody>
            <tr>
            </tr>
        </tbody>
        </table> 

  </div>

  <div class="tab-content" id="imaging">
    
    <table class="tab-imaging" id="tab-imaging"> 
        <thead> 
            <tr> 
                    
            </tr> 
        </thead>

        <tbody>
            <tr>
            </tr>
        </tbody>
        </table> 

  </div>

  <div class="tab-content" id="technicalinfo">
    
    <table class="tab-technicalinfo" id="tab-technicalinfo"> 
        <thead> 
            <tr> 
                    
            </tr> 
        </thead>

        <tbody>
            <tr>
            </tr>
        </tbody>
        </table> 

  </div>


  <div class="tab-content" id="dosedistribution">
    
    <table class="tab-dosedistribution" id="tab-dosedistribution"> 
        <thead> 
            <tr> 
                    
            </tr> 
        </thead>

        <tbody>
            <tr>
            </tr>
        </tbody>
        </table> 

  </div>


  <div class="tab-content" id="patientgroup">
    
    <table class="tab-patientgroup" id="tab-patientgroup"> 
        <thead> 
            <tr> 
                    
            </tr> 
        </thead>

        <tbody>
            <tr>
            </tr>
        </tbody>
        </table> 

  </div>


  <div class="tab-content" id="references">
    
    <table class="tab-references" id="tab-references"> 
        <thead> 
            <tr> 
                    
            </tr> 
        </thead>

        <tbody>
            <tr>
            </tr>
        </tbody>
        </table> 

  </div> 

  <div class="tab-content" id="quality">
    
    <table class="tab-quality" id="tab-quality"> 
        <thead> 
            <tr> 
                    
            </tr> 
        </thead>

        <tbody>
            <tr>
            </tr>
        </tbody>
        </table> 

  </div>

  
 </div> 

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