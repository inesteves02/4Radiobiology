-- Schema dump of db_4radbl (structure only, no data)
SET FOREIGN_KEY_CHECKS=0;

DROP TABLE IF EXISTS `clinicalresponsedata`;
CREATE TABLE `clinicalresponsedata` (
  `idResponseData` int(11) NOT NULL AUTO_INCREMENT,
  `nbDataPoints` int(11) DEFAULT NULL,
  `administratedDoses` text DEFAULT NULL,
  `responseProbabilities` text DEFAULT NULL,
  `confidentialInterval60` text DEFAULT NULL,
  `confidentialInterval90` text DEFAULT NULL,
  `responseRange` text DEFAULT NULL,
  PRIMARY KEY (`idResponseData`)
) ENGINE=InnoDB DEFAULT CHARSET=latin1 COLLATE=latin1_swedish_ci;

DROP TABLE IF EXISTS `dosedistribution`;
CREATE TABLE `dosedistribution` (
  `idDoseDistribution` int(11) NOT NULL AUTO_INCREMENT,
  `idRefDoseAlgorithm` int(11) DEFAULT NULL,
  `physicalToBiological` tinyint(1) DEFAULT NULL,
  `referenceFraction_Gy` float DEFAULT NULL,
  `alphaBetaTreatmentConversion_Gy` float DEFAULT NULL,
  `heterogeneityCorrection` tinyint(1) DEFAULT NULL,
  `calculationGrid_mm3` float DEFAULT NULL,
  PRIMARY KEY (`idDoseDistribution`),
  KEY `idRefDoseAlgorithm` (`idRefDoseAlgorithm`),
  CONSTRAINT `dosedistribution_ibfk_1` FOREIGN KEY (`idRefDoseAlgorithm`) REFERENCES `ref_dosealgorithm` (`idRefDoseAlgorithm`)
) ENGINE=InnoDB AUTO_INCREMENT=205 DEFAULT CHARSET=latin1 COLLATE=latin1_swedish_ci;

DROP TABLE IF EXISTS `followup`;
CREATE TABLE `followup` (
  `idFollowUp` int(11) NOT NULL AUTO_INCREMENT,
  `idRefExams` int(11) DEFAULT NULL,
  `duration_Year` int(11) DEFAULT NULL,
  `periodicity` text DEFAULT NULL,
  `objectiveAssessment` text DEFAULT NULL,
  `subjectiveAssessment` text DEFAULT NULL,
  `questionnary` text DEFAULT NULL,
  `comments` text DEFAULT NULL,
  `timeModelEndpoint` text DEFAULT NULL,
  `endpointDescription` text CHARACTER SET utf8mb4 COLLATE utf8mb4_uca1400_ai_ci DEFAULT NULL,
  PRIMARY KEY (`idFollowUp`),
  KEY `idRefExams` (`idRefExams`),
  CONSTRAINT `followup_ibfk_1` FOREIGN KEY (`idRefExams`) REFERENCES `ref_exams` (`idRefExams`)
) ENGINE=InnoDB AUTO_INCREMENT=205 DEFAULT CHARSET=latin1 COLLATE=latin1_swedish_ci;

DROP TABLE IF EXISTS `glossary`;
CREATE TABLE `glossary` (
  `idGlossary` int(11) NOT NULL AUTO_INCREMENT,
  `term` varchar(250) NOT NULL,
  `definition` text DEFAULT NULL,
  `readMore` text DEFAULT NULL,
  `visible` tinyint(1) NOT NULL DEFAULT 1,
  PRIMARY KEY (`idGlossary`),
  KEY `term` (`term`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;

DROP TABLE IF EXISTS `institutioninformation`;
CREATE TABLE `institutioninformation` (
  `idInstitutionInformation` int(11) NOT NULL AUTO_INCREMENT,
  `nameInstitution` varchar(250) DEFAULT NULL,
  `department` varchar(250) DEFAULT NULL,
  `country` varchar(250) DEFAULT NULL,
  `startDate` date DEFAULT NULL,
  `endDate` date DEFAULT NULL,
  PRIMARY KEY (`idInstitutionInformation`)
) ENGINE=InnoDB AUTO_INCREMENT=205 DEFAULT CHARSET=latin1 COLLATE=latin1_swedish_ci;

DROP TABLE IF EXISTS `patientgroup`;
CREATE TABLE `patientgroup` (
  `idPatientGroup` int(11) NOT NULL AUTO_INCREMENT,
  `numberPopulation` int(11) DEFAULT NULL,
  `fractionFemale` float DEFAULT NULL,
  `fractionMale` float DEFAULT NULL,
  `ageMean` float DEFAULT NULL,
  `ageRangeMin` float DEFAULT NULL,
  `ageRangeMax` float DEFAULT NULL,
  `otherTreatments` enum('pre-operative','surgery','radiotherapy','chemotherapy','null') DEFAULT NULL,
  `chemotherapy` varchar(250) DEFAULT NULL,
  `karnofskyScore_percentage` float DEFAULT NULL,
  `clinicalHistory` text DEFAULT NULL,
  `comments` text DEFAULT NULL,
  PRIMARY KEY (`idPatientGroup`)
) ENGINE=InnoDB AUTO_INCREMENT=205 DEFAULT CHARSET=latin1 COLLATE=latin1_swedish_ci;

DROP TABLE IF EXISTS `prescription`;
CREATE TABLE `prescription` (
  `idPrescription` int(11) NOT NULL AUTO_INCREMENT,
  `volume` text DEFAULT NULL,
  `meanTotalDose_Gy` float DEFAULT NULL,
  `meanTotalDose_String` text DEFAULT NULL,
  `totalDoseRange` text DEFAULT NULL,
  `totalDoseStandardDeviation` float DEFAULT NULL,
  `fractionPerWeek` float DEFAULT NULL,
  `numberFractionPerDay` float DEFAULT NULL,
  `dosePerFraction` float DEFAULT NULL,
  `overallTreatmentTime` int(11) DEFAULT NULL,
  `comments` text DEFAULT NULL,
  PRIMARY KEY (`idPrescription`)
) ENGINE=InnoDB AUTO_INCREMENT=205 DEFAULT CHARSET=latin1 COLLATE=latin1_swedish_ci;

DROP TABLE IF EXISTS `ref_dosealgorithm`;
CREATE TABLE `ref_dosealgorithm` (
  `idRefDoseAlgorithm` int(11) NOT NULL AUTO_INCREMENT,
  `nameAlgorithm` enum('collapsedCone','pencilBeams','AAA','NULL') DEFAULT NULL,
  `language` enum('en_EN','en_US','fr_FR','fr_CA','pt_PT','pt_BR') DEFAULT NULL,
  PRIMARY KEY (`idRefDoseAlgorithm`)
) ENGINE=InnoDB AUTO_INCREMENT=5 DEFAULT CHARSET=latin1 COLLATE=latin1_swedish_ci;

DROP TABLE IF EXISTS `ref_endpoint`;
CREATE TABLE `ref_endpoint` (
  `idEndpoint` int(11) NOT NULL AUTO_INCREMENT,
  `idExams` int(11) DEFAULT NULL,
  `nameEndpoint` varchar(250) DEFAULT NULL,
  `tissue` varchar(250) DEFAULT NULL,
  `severity` text CHARACTER SET utf8mb4 COLLATE utf8mb4_uca1400_ai_ci DEFAULT NULL,
  `scoringCriteria` text CHARACTER SET utf8mb4 COLLATE utf8mb4_uca1400_ai_ci DEFAULT NULL,
  `guidelines` text DEFAULT NULL,
  `linkToEndpoint` text DEFAULT NULL,
  `language` enum('en_EN','en_US','fr_FR','fr_CA','pt_PT','pt_BR') DEFAULT NULL,
  PRIMARY KEY (`idEndpoint`)
) ENGINE=InnoDB AUTO_INCREMENT=101 DEFAULT CHARSET=latin1 COLLATE=latin1_swedish_ci;

DROP TABLE IF EXISTS `ref_exams`;
CREATE TABLE `ref_exams` (
  `idRefExams` int(11) NOT NULL AUTO_INCREMENT,
  `nameExams` enum('Bloodtest','MRI','Angiography','X-Ray exam') DEFAULT NULL,
  `nameexams_String` text DEFAULT NULL,
  `language` enum('en_EN','en_US','fr_FR','fr_CA','pt_PT','pt_BR') DEFAULT NULL,
  PRIMARY KEY (`idRefExams`)
) ENGINE=InnoDB DEFAULT CHARSET=latin1 COLLATE=latin1_swedish_ci;

DROP TABLE IF EXISTS `ref_imaging`;
CREATE TABLE `ref_imaging` (
  `idRefImaging` int(11) NOT NULL AUTO_INCREMENT,
  `type` enum('CT','MRI','PET','US','CBCT','EPID','SPECT','CECT') DEFAULT NULL,
  `language` enum('en_EN','en_US','fr_FR','fr_CA','pt_PT','pt_BR') DEFAULT NULL,
  PRIMARY KEY (`idRefImaging`)
) ENGINE=InnoDB DEFAULT CHARSET=latin1 COLLATE=latin1_swedish_ci;

DROP TABLE IF EXISTS `ref_modality`;
CREATE TABLE `ref_modality` (
  `idRefModality` int(11) NOT NULL AUTO_INCREMENT,
  `modality` enum('60Co','137Cs','192Ir','135I','X-Rays','Electrons','Protons','Carbon ions','Photons','Photons Electrons') DEFAULT NULL,
  `meanEnergy` float DEFAULT NULL,
  `language` enum('en_EN','en_US','fr_FR','fr_CA','pt_PT','pt_BR') DEFAULT NULL,
  PRIMARY KEY (`idRefModality`)
) ENGINE=InnoDB AUTO_INCREMENT=3 DEFAULT CHARSET=latin1 COLLATE=latin1_swedish_ci;

DROP TABLE IF EXISTS `ref_model`;
CREATE TABLE `ref_model` (
  `idRefModel` int(11) NOT NULL AUTO_INCREMENT,
  `nameModel` varchar(250) DEFAULT NULL,
  `parameter1Name` varchar(250) DEFAULT NULL,
  `parameter1Unit` varchar(250) DEFAULT NULL,
  `parameter2Name` varchar(250) DEFAULT NULL,
  `parameter2Unit` varchar(250) DEFAULT NULL,
  `parameter3Name` varchar(250) DEFAULT NULL,
  `parameter3Unit` varchar(250) DEFAULT NULL,
  `parameter4Name` varchar(250) DEFAULT NULL,
  `parameter4Unit` varchar(250) DEFAULT NULL,
  `parameter5Name` varchar(250) DEFAULT NULL,
  `parameter5Unit` varchar(250) DEFAULT NULL,
  `language` enum('en_EN','en_US','fr_FR','fr_CA','pt_PT','pt_BR') DEFAULT NULL,
  `nameReference` text DEFAULT NULL,
  `linkReference` varchar(250) DEFAULT NULL,
  PRIMARY KEY (`idRefModel`)
) ENGINE=InnoDB AUTO_INCREMENT=12 DEFAULT CHARSET=latin1 COLLATE=latin1_swedish_ci;

DROP TABLE IF EXISTS `ref_planningsystem`;
CREATE TABLE `ref_planningsystem` (
  `idRefPlanningSystem` int(11) NOT NULL AUTO_INCREMENT,
  `planningSystem` enum('Artemis','TMS','Nucletron','Pinnacle','ScandiPlan','Pinnacle3','ISOgray','iPlan','XiO','Monaco','Theraplan Plus','Oncentra MasterPlan','Oncentra Prostate','Oncentra GYN','Plato RTS','Plato BPS','Cad Plan','Corvus','KL-Medical Electron Linear\n	Accelerator','Prowess 3-D','Brachyvision','Leksell GammaPlan','Eclipse','VariSeed','RayStation','U-MPlan') DEFAULT NULL,
  `manufacture` text DEFAULT NULL,
  `language` enum('en_EN','en_US','fr_FR','fr_CA','pt_PT','pt_BR') DEFAULT NULL,
  PRIMARY KEY (`idRefPlanningSystem`)
) ENGINE=InnoDB DEFAULT CHARSET=latin1 COLLATE=latin1_swedish_ci;

DROP TABLE IF EXISTS `ref_structure`;
CREATE TABLE `ref_structure` (
  `idRefStructure` int(11) NOT NULL AUTO_INCREMENT,
  `nameStructure` varchar(250) DEFAULT NULL,
  `type` enum('OAR','Target') DEFAULT NULL,
  `language` enum('en_EN','en_US','fr_FR','fr_CA','pt_PT','pt_BR') DEFAULT NULL,
  PRIMARY KEY (`idRefStructure`)
) ENGINE=InnoDB AUTO_INCREMENT=41 DEFAULT CHARSET=latin1 COLLATE=latin1_swedish_ci;

DROP TABLE IF EXISTS `ref_technique`;
CREATE TABLE `ref_technique` (
  `idRefTechnique` int(11) NOT NULL AUTO_INCREMENT,
  `technique` enum('3DCRT','IMRT','VMAT','Tomo','Radiosurgery','SRT','SBRT','SRS') DEFAULT NULL,
  `language` enum('en_EN','en_US','fr_FR','fr_CA','pt_PT','pt_BR') DEFAULT NULL,
  `nameTechnique` text DEFAULT NULL,
  PRIMARY KEY (`idRefTechnique`)
) ENGINE=InnoDB DEFAULT CHARSET=latin1 COLLATE=latin1_swedish_ci;

DROP TABLE IF EXISTS `ref_tumor`;
CREATE TABLE `ref_tumor` (
  `idRefTumor` int(11) NOT NULL AUTO_INCREMENT,
  `typeTumor` text DEFAULT NULL,
  `language` enum('en_EN','en_US','fr_FR','fr_CA','pt_PT','pt_BR') DEFAULT NULL,
  PRIMARY KEY (`idRefTumor`)
) ENGINE=InnoDB AUTO_INCREMENT=17 DEFAULT CHARSET=latin1 COLLATE=latin1_swedish_ci;

DROP TABLE IF EXISTS `reference_pub`;
CREATE TABLE `reference_pub` (
  `idReference` int(11) NOT NULL AUTO_INCREMENT,
  `nameAuthor` text CHARACTER SET utf8mb4 COLLATE utf8mb4_uca1400_ai_ci DEFAULT NULL,
  `title` text CHARACTER SET utf8mb4 COLLATE utf8mb4_uca1400_ai_ci DEFAULT NULL,
  `publication` text CHARACTER SET utf8mb4 COLLATE utf8mb4_uca1400_ai_ci DEFAULT NULL,
  `year` year(4) DEFAULT NULL,
  `othersInfo` text CHARACTER SET utf8mb4 COLLATE utf8mb4_uca1400_ai_ci DEFAULT NULL,
  `doi` text CHARACTER SET utf8mb4 COLLATE utf8mb4_uca1400_ai_ci DEFAULT NULL,
  `url` text CHARACTER SET utf8mb4 COLLATE utf8mb4_uca1400_ai_ci DEFAULT NULL,
  PRIMARY KEY (`idReference`)
) ENGINE=InnoDB AUTO_INCREMENT=205 DEFAULT CHARSET=latin1 COLLATE=latin1_swedish_ci;

DROP TABLE IF EXISTS `structure`;
CREATE TABLE `structure` (
  `idStructure` int(11) NOT NULL AUTO_INCREMENT,
  `idRefStructure` int(11) DEFAULT NULL,
  `idPlanningImaging` int(11) DEFAULT NULL,
  `idSetupImaging` int(11) DEFAULT NULL,
  `type` enum('OAR','Target') DEFAULT NULL,
  `outlineDescription` text DEFAULT NULL,
  `sliceThickness1_Mm` float DEFAULT NULL,
  `sliceThickness2_Mm` float DEFAULT NULL,
  PRIMARY KEY (`idStructure`),
  KEY `idRefStructure` (`idRefStructure`),
  KEY `idPlanningImaging` (`idPlanningImaging`),
  KEY `idSetupImaging` (`idSetupImaging`),
  CONSTRAINT `structure_ibfk_1` FOREIGN KEY (`idRefStructure`) REFERENCES `ref_structure` (`idRefStructure`),
  CONSTRAINT `structure_ibfk_2` FOREIGN KEY (`idPlanningImaging`) REFERENCES `ref_imaging` (`idRefImaging`),
  CONSTRAINT `structure_ibfk_3` FOREIGN KEY (`idSetupImaging`) REFERENCES `ref_imaging` (`idRefImaging`)
) ENGINE=InnoDB AUTO_INCREMENT=205 DEFAULT CHARSET=latin1 COLLATE=latin1_swedish_ci;

DROP TABLE IF EXISTS `studiedmodel`;
CREATE TABLE `studiedmodel` (
  `idStudiedModel` int(11) NOT NULL AUTO_INCREMENT,
  `idRefModel` int(11) DEFAULT NULL,
  `idStructure` int(11) DEFAULT NULL,
  `idEndpoint` int(11) DEFAULT NULL,
  `idReference` int(11) DEFAULT NULL,
  `idResponseData` int(11) DEFAULT NULL,
  `doseAxis` text DEFAULT NULL,
  `vEff` float DEFAULT NULL,
  `parameter1Value` float DEFAULT NULL,
  `parameter1ConfInterval95min` float DEFAULT NULL,
  `parameter1ConfInterval95max` float DEFAULT NULL,
  `parameter1ConfInterval68min` float DEFAULT NULL,
  `parameter1ConfInterval68max` float DEFAULT NULL,
  `parameter1StandardDeviation` float DEFAULT NULL,
  `parameter2Value` float DEFAULT NULL,
  `parameter2ConfInterval95min` float DEFAULT NULL,
  `parameter2ConfInterval95max` float DEFAULT NULL,
  `parameter2ConfInterval68min` float DEFAULT NULL,
  `parameter2ConfInterval68max` float DEFAULT NULL,
  `parameter2StandardDeviation` float DEFAULT NULL,
  `parameter3Value` float DEFAULT NULL,
  `parameter3ConfInterval95min` float DEFAULT NULL,
  `parameter3ConfInterval95max` float DEFAULT NULL,
  `parameter3ConfInterval68min` float DEFAULT NULL,
  `parameter3ConfInterval68max` float DEFAULT NULL,
  `parameter3StandardDeviation` float DEFAULT NULL,
  `parameter4Value` float DEFAULT NULL,
  `parameter4ConfInterval95min` float DEFAULT NULL,
  `parameter4ConfInterval95max` float DEFAULT NULL,
  `parameter4ConfInterval68min` float DEFAULT NULL,
  `parameter4ConfInterval68max` float DEFAULT NULL,
  `parameter4StandardDeviation` float DEFAULT NULL,
  `parameter5Value` float DEFAULT NULL,
  `parameter5ConfInterval95min` float DEFAULT NULL,
  `parameter5ConfInterval95max` float DEFAULT NULL,
  `parameter5ConfInterval68min` float DEFAULT NULL,
  `parameter5ConfInterval68max` float DEFAULT NULL,
  `parameter5StandardDeviation` float DEFAULT NULL,
  `method` varchar(250) DEFAULT NULL,
  `quid` varchar(250) DEFAULT NULL,
  `p` varchar(250) DEFAULT NULL,
  `auc` text DEFAULT NULL,
  `aic` text DEFAULT NULL,
  PRIMARY KEY (`idStudiedModel`),
  KEY `idRefModel` (`idRefModel`),
  KEY `idStructure` (`idStructure`),
  KEY `idEndpoint` (`idEndpoint`),
  KEY `idReference` (`idReference`),
  KEY `idResponseData` (`idResponseData`),
  CONSTRAINT `studiedmodel_ibfk_1` FOREIGN KEY (`idRefModel`) REFERENCES `ref_model` (`idRefModel`),
  CONSTRAINT `studiedmodel_ibfk_2` FOREIGN KEY (`idStructure`) REFERENCES `structure` (`idStructure`),
  CONSTRAINT `studiedmodel_ibfk_3` FOREIGN KEY (`idEndpoint`) REFERENCES `ref_endpoint` (`idEndpoint`),
  CONSTRAINT `studiedmodel_ibfk_4` FOREIGN KEY (`idReference`) REFERENCES `reference_pub` (`idReference`),
  CONSTRAINT `studiedmodel_ibfk_5` FOREIGN KEY (`idResponseData`) REFERENCES `clinicalresponsedata` (`idResponseData`)
) ENGINE=InnoDB AUTO_INCREMENT=205 DEFAULT CHARSET=latin1 COLLATE=latin1_swedish_ci;

DROP TABLE IF EXISTS `treatmentplan`;
CREATE TABLE `treatmentplan` (
  `idTreatmentPlan` int(11) NOT NULL AUTO_INCREMENT,
  `idFollowUp` int(11) DEFAULT NULL,
  `idDoseDistribution` int(11) DEFAULT NULL,
  `idPatientGroup` int(11) DEFAULT NULL,
  `idTumor` int(11) DEFAULT NULL,
  `idPrescription` int(11) DEFAULT NULL,
  `idEndpoint` int(11) DEFAULT NULL,
  `idStudiedModel` int(11) DEFAULT NULL,
  `idInstitutionInformation` int(11) DEFAULT NULL,
  `idRefTechnique` int(11) DEFAULT NULL,
  `idRefModality` int(11) DEFAULT NULL,
  `idRefPlanningSystem` int(11) DEFAULT NULL,
  `idPlanningImaging` int(11) DEFAULT NULL,
  `idIGRTImaging` int(11) DEFAULT NULL,
  `idReference` int(11) DEFAULT NULL,
  `immobilizationSystem` text DEFAULT NULL,
  `beamGantryDirection` float DEFAULT NULL,
  `beamCollimatorDirection` float DEFAULT NULL,
  `couchDirection` text DEFAULT NULL,
  `accessories_String` text DEFAULT NULL,
  `treatmentUnit` varchar(250) DEFAULT NULL,
  `energy` float DEFAULT NULL,
  `energy_String` varchar(250) DEFAULT NULL,
  `field_String` text DEFAULT NULL,
  `versionTPS` varchar(250) DEFAULT NULL,
  PRIMARY KEY (`idTreatmentPlan`),
  KEY `idFollowUp` (`idFollowUp`),
  KEY `idDoseDistribution` (`idDoseDistribution`),
  KEY `idPatientGroup` (`idPatientGroup`),
  KEY `idTumor` (`idTumor`),
  KEY `idPrescription` (`idPrescription`),
  KEY `idEndpoint` (`idEndpoint`),
  KEY `idStudiedModel` (`idStudiedModel`),
  KEY `idInstitutionInformation` (`idInstitutionInformation`),
  KEY `idRefTechnique` (`idRefTechnique`),
  KEY `idRefModality` (`idRefModality`),
  KEY `idRefPlanningSystem` (`idRefPlanningSystem`),
  KEY `idPlanningImaging` (`idPlanningImaging`),
  KEY `idIGRTImaging` (`idIGRTImaging`),
  CONSTRAINT `treatmentplan_ibfk_1` FOREIGN KEY (`idFollowUp`) REFERENCES `followup` (`idFollowUp`),
  CONSTRAINT `treatmentplan_ibfk_10` FOREIGN KEY (`idRefPlanningSystem`) REFERENCES `ref_planningsystem` (`idRefPlanningSystem`),
  CONSTRAINT `treatmentplan_ibfk_11` FOREIGN KEY (`idPlanningImaging`) REFERENCES `ref_imaging` (`idRefImaging`),
  CONSTRAINT `treatmentplan_ibfk_12` FOREIGN KEY (`idIGRTImaging`) REFERENCES `ref_imaging` (`idRefImaging`),
  CONSTRAINT `treatmentplan_ibfk_2` FOREIGN KEY (`idDoseDistribution`) REFERENCES `dosedistribution` (`idDoseDistribution`),
  CONSTRAINT `treatmentplan_ibfk_3` FOREIGN KEY (`idPatientGroup`) REFERENCES `patientgroup` (`idPatientGroup`),
  CONSTRAINT `treatmentplan_ibfk_4` FOREIGN KEY (`idTumor`) REFERENCES `tumor` (`idTumor`),
  CONSTRAINT `treatmentplan_ibfk_5` FOREIGN KEY (`idPrescription`) REFERENCES `prescription` (`idPrescription`),
  CONSTRAINT `treatmentplan_ibfk_6` FOREIGN KEY (`idEndpoint`) REFERENCES `ref_endpoint` (`idEndpoint`),
  CONSTRAINT `treatmentplan_ibfk_7` FOREIGN KEY (`idInstitutionInformation`) REFERENCES `institutioninformation` (`idInstitutionInformation`),
  CONSTRAINT `treatmentplan_ibfk_8` FOREIGN KEY (`idRefTechnique`) REFERENCES `ref_technique` (`idRefTechnique`),
  CONSTRAINT `treatmentplan_ibfk_9` FOREIGN KEY (`idRefModality`) REFERENCES `ref_modality` (`idRefModality`)
) ENGINE=InnoDB AUTO_INCREMENT=205 DEFAULT CHARSET=latin1 COLLATE=latin1_swedish_ci;

DROP TABLE IF EXISTS `tumor`;
CREATE TABLE `tumor` (
  `idTumor` int(11) NOT NULL AUTO_INCREMENT,
  `idRefTumor` int(11) DEFAULT NULL,
  `location` varchar(250) DEFAULT NULL,
  `subLocation` varchar(250) DEFAULT NULL,
  `stageTumorTNM` text DEFAULT NULL,
  `cancerStageAJCC` text DEFAULT NULL,
  `gtvVolume_cm3` float DEFAULT NULL,
  `ctvVolume_cm3` float DEFAULT NULL,
  `ptvVolume_cm3` float DEFAULT NULL,
  `histologicFinding` text DEFAULT NULL,
  PRIMARY KEY (`idTumor`),
  KEY `idRefTumor` (`idRefTumor`),
  CONSTRAINT `tumor_ibfk_1` FOREIGN KEY (`idRefTumor`) REFERENCES `ref_tumor` (`idRefTumor`)
) ENGINE=InnoDB AUTO_INCREMENT=205 DEFAULT CHARSET=latin1 COLLATE=latin1_swedish_ci;

SET FOREIGN_KEY_CHECKS=1;