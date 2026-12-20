<?php 

// Deteta onde está a correr: localhost (XAMPP) ou produção (FCUL)
$isLocal = in_array($_SERVER['SERVER_NAME'] ?? 'localhost', ['localhost', '127.0.0.1']);

if ($isLocal) {
    $host     = '127.0.0.1';
    $username = 'root';
    $password = 'root';
} else {
    // FILL IN on the web server only (ask the site owner). Never commit the
    // filled-in values: this repository is public. See README -> Configuration.
    $host     = '';   // production database host
    $username = '';   // production database user
    $password = '';   // production database password
}
$db = 'db_4radbl'; //dataabase
$charset = 'utf8mb4';

$dsn = "mysql:host=$host;dbname=$db;charset=$charset"; //do the Data Source Name

$options = [
    PDO::ATTR_ERRMODE            => PDO::ERRMODE_EXCEPTION,
    PDO::ATTR_DEFAULT_FETCH_MODE => PDO::FETCH_ASSOC,
    PDO::ATTR_EMULATE_PREPARES   => false,
];

try{
    $pdo = new PDO($dsn, $username, $password, $options );

} catch (\PDOException $e) {
    echo "Error connecting to database: " . $e->getMessage() ; 
    exit; 
}; 

?> 