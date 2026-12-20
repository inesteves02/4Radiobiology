<?php require_once __DIR__ . '/includes/nav_active.php'; /* navActive() for the navbar */ ?>
<!-- index.php -->
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <title>4Radiobiology</title>
  <link rel="stylesheet" href="assets/css/style.css?v=<?php echo filemtime(__DIR__ . '/assets/css/style.css'); ?>">
  <link rel="stylesheet" href="assets/css/style_home.css?v=<?php echo filemtime(__DIR__ . '/assets/css/style_home.css'); ?>">
  <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.5.0/css/all.min.css">
</head>
<script src="assets/js/index.js?v=<?php echo filemtime(__DIR__ . '/assets/js/index.js'); ?>" defer></script>
<body>
<header> 
<div class="navbar"> 
    <a href="index.php"><img src="assets/images/4RBlogov3.png" alt="4RB Logo" class="section-logo-navbar" />
    <a href="index.php"<?php echo navActive('index.php'); ?>> Home </a> 
    <a href="models_available.php"<?php echo navActive('models_available.php', 'model_description.php', 'more_details.php'); ?>>Endpoints Models Description </a>
    <a href="design3.php"<?php echo navActive('design3.php'); ?>>Model Comparison</a>
    <a href="glossary.php"<?php echo navActive('glossary.php'); ?>> Glossary </a>
    <a href="useful_links.php"<?php echo navActive('useful_links.php'); ?>> Useful Links </a>
    <a href="index.php" class="site-title">4Radiobiology Library</a>
    </div>
</div> 

</header> 


<main class="page-main content-container"> 

  <section class="info-section">
  <p><p>
    <h2>4Radiobiology – An Online Library of Dose–Response Models</h2>
    <p><p>
The website <strong>4Radiobiology</strong> is an open digital library dedicated to radiobiological models that describe tissues response to radiation therapy. By combining data collection, intuitive visualization, and online access, the platform enables users to quickly find, explore and compare dose–response data reported in the literature.
</p>
<p>
This work is an ongoing effort developed by a multidisciplinary consortium of researchers in medical physics, radiation oncology, and informatics engineering. Its goal is to make radiobiological knowledge more accessible, transparent, and easier to use in both research and clinical practice.
</p>
<p>
Radiobiological models were extracted from the scientific literature and systematically organized in a structured platform. This approach allows users to efficiently access and evaluate published radiobiological data without the need for time-consuming manual searches.
</p>
<p>
As of the end of 2025, the database includes NTCP models manually collected from publications spanning 1996 to 2022, covering multiple organs, endpoints, and radiation-induced toxicities. The library currently features the most widely used NTCP model types, including the Lyman–Kutcher–Burman model, Relative Seriality, Logistic, Logit, Poisson and Weibull models, with data reported for 20 organs at risk. Additional model types and datasets will be incorporated in future updates.
</p>
<p>
<strong>4Radiobiology</strong> offers a clear and structured overview of existing NTCP models. With just a few clicks, users can compare model parameters, visualize dose–response curves, and directly access the original source publications. Advanced filtering tools allow exploration by organ, endpoint, or model type, helping users to quickly identify relevant information. By centralizing and standardizing radiobiological data, the platform saves time, supports reproducibility, and enhances clinical and research workflows.
</p>
<p>
We plan to integrate machine-learning methods to automatically extract model information from newly published studies, enabling continuous and scalable growth of the database. Our long-term vision is to establish 4Radiobiology as a comprehensive reference and search platform for radiobiological models, supporting both clinical decision-making and advanced research.
</p>
<p>
We welcome contributions from the community. If you would like to add new models, suggest improvements, or report inaccuracies, please do not hesitate to contact us.
</p>
<h2>Background</h2>
<p>
Normal Tissue Complication Probability (NTCP) models are used to estimate the risk of normal tissue side effects after radiation therapy based on the planned or, ideally, the delivered dose distribution. NTCP describes the likelihood that a patient will develop a complication depending on the radiation dose received by an organ.
</p>
<p>
The understanding of normal tissue tolerance was first shaped by the work of Emami et al. (1991), who defined critical dose limits for many organs. Later, the Lyman model (1985) and its extension by Kutcher and Burman (1989) introduced a mathematical way to describe the relation between radiation dose, organ volume, and complication risk. These models laid the groundwork for later NTCP research and were expanded by the QUANTEC initiative (Bentzen et al., 2010), which summarized normal tissue tolerance data based on modern treatment techniques.
</p>
<h2>Contacts</h2>
<p>
Email: <a href="mailto:4radiobiology@fc.ul.pt">4radiobiology@fc.ul.pt</a>
</p>
</p>  
  </section>

  <section class="info-section with-logo">
    <div class="section-header">
        <h2>About IBEB</h2>
        <a href="https://ibeb.ciencias.ulisboa.pt/en/home-2/" target="_blank"><img src="assets/images/ibeb_footer.jpeg" alt="IBEB Logo" class="section-logo-right" /></a>

    </div>
    <p>
      The 
      <a href="https://ibeb.ciencias.ulisboa.pt/en/home-2/" target="_blank">
        <strong>Institute of Biophysics and Biomedical Engineering (IBEB)</strong></a> is a research unit of the 
        <a href="https://www.ulisboa.pt/en/unidade-organica/faculdade-de-ciencias" target="_blank"> <strong> Faculty of Sciences of the University of Lisbon</strong></a> 
        which is legally represented by 
        <a href="http://www.fciencias-id.pt" target= "_blank"> <strong> FCiências.ID – Associação para a Investigação e Desenvolvimento de Ciências. </strong>
        </a> 
    </p>

    <p> 
        <a href="https://ibeb.ciencias.ulisboa.pt/en/home-2/" target="_blank"> <strong> IBEB</strong></a> was founded in <strong> 1992</strong>, and its activities are focused on <strong> research </strong> and <strong> postgraduate teaching</strong>. 
        Research carried out at IBEB covers <strong> Biophysics </strong> and  <strong> Biomedical Engineering </strong> approaches to understand some <strong> human health disorders</strong>. 
    </p>
    <p> 
        IBEB’s scientific activity is organized into <strong> 3 transversal research lines</strong>, distributed by its <strong> 25 full members</strong>.
    </p> 
    </section>
    
  <section class="info-section">
    <h2> Project Team</h2>
    <p>
        <strong> 
			</a><a href="https://ibeb.ciencias.ulisboa.pt/en/brigida-da-costa-ferreira-2/" target="_blank">
			    <span class="name">Brigida Ferreira</span></a>		
			</a><a href="#">
			    <span class="name">Lina Belbouri</span></a>
            </a><a href="https://ibeb.ciencias.ulisboa.pt/en/daniela-godinho-2/" target="_blank">
			    <span class="name">Daniela Godinho</span></a>
            </a><a href="https://www.researchgate.net/profile/Eleftheria-Alevronta" target="_blank">
			    <span class="name">Eleftheria Alevronta</span></a>
            </a><a href="https://www.linkedin.com/in/lora-markovska-a0ab7215b/" target="_blank">
			    <span class="name">Lora Markovska</span></a>
			</a><a href="https://lasige.pt/member/ines-esteves/" target="_blank">
			    <span class="name">Inês Esteves</span></a>
			</a><a href="https://ciencias.ulisboa.pt/pt/perfil/mcbarros" target="_blank">
			    <span class="name">Márcia Barros</span></a>
			</a><a href="#"><span class="name">Emilia Morgado Santos</span></a>
			</a><a href="#"><span class="name">Diana Aires</span></a>
			
        </strong>
    </p>

        <div class="logos-container">
		<!-- First row -->
    <div class="logo-row">
        <a href="https://ibeb.ciencias.ulisboa.pt/en/home-2/" target="_blank">
		    <img src="assets/images/ibeb_footer.jpeg" alt="IBEB Logo" class="section-logo-many-right" />
        <a href="https://www.ulisboa.pt/" target="_blank">
		    <img src="assets/images/logo-ulisboa.png" alt="IBEB Logo 3" class="section-logo-many-right" /></a>
        <a href="https://ciencias.ulisboa.pt/en" target="_blank">
		    <img src="assets/images/ciencias_college_footer.png" alt="IBEB Logo 2" class="section-logo-many-right" /></a>
	    <a href="https://www.klinikumchemnitz.de/kliniken-bereiche/kliniken/radioonkologie" target="_blank">
     	    <img src="assets/images/logo_KC_ohne.png" alt="KC_ohne" class="section-logo-many-right" /></a>
		<a href="https://lasige.pt/" target="_blank">
		     <img src="assets/images/lasige_footer.png" alt="LASIGE Logo" class="section-logo-many-right" /></a>
		<a href="https://www.fct.pt/" target="_blank">
		     <img src="assets/images/fct-logo.png" alt="IBEB Logo 4" class="section-logo-many-right" /></a>
    </div>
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
