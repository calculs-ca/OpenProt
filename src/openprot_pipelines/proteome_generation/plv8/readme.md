
# Setup de l'environement PLV8  


Cette doc assume deux choses :

1. Il est plus pratique de rouler node/npm dans une VM, cette doc assume que npm roule dans la VM

2. que le projet "root" est site-altorf 


## 1 Installer NPM

`sudo apt-get install nodejs`

## 2 Installer dépendances

`npm install`


Il y aura des warnings du genre :  

`
npm WARN babel-loader@7.1.2 requires a peer of webpack@2 || 3 but none is installed. You must install peer dependencies yourself.
npm WARN altorf@1.0.0 license should be a valid SPDX license expression
npm WARN optional SKIPPING OPTIONAL DEPENDENCY: assert-plus@1.0.0 (node_modules/fsevents/node_modules/dashdash/node_modules/assert-plus):
npm WARN enoent SKIPPING OPTIONAL DEPENDENCY: ENOENT: no such file or directory, open '/vagrant/altorf/node_modules/fsevents/node_modules/dashdash/node_modules/assert-plus/package.json.2228326026'
npm WARN optional SKIPPING OPTIONAL DEPENDENCY: assert-plus@1.0.0 (node_modules/fsevents/node_modules/getpass/node_modules/assert-plus):
`

Il peuvent être ignorés


## 3 activer le tunnel vers la BD


Activer le tunnel vers la BD 

`vagrant ssh`
 
`ssh -N -L 7772:204.19.23.72:5432 maxl@204.19.23.63 `

NOTE: le fichier ./package.json contient des settings qui doivent matcher avec le tunnel (-d 'annotations -p 7772 -h 127.0.0.1 -U altprot') :  
 
`"plv8": "node node_modules/es6-to-plv8/cmd.js -n altorf -f altorf/python-lib/plv8/exportedFuncs.js -o altorf/python-lib/plv8/allPGFuncs -a -b ./.babelrc -e altorf/python-lib/plv8/funcDefs.json -d 'annotations -p 7772 -h 127.0.0.1 -U altprot'"`

## 4 activer le "live update" du code plv8 

mettre le PW de la BD dans une var d'env dans la VM : 

`export PGPASSWORD=LE_PASSWORD`
 
`npm run plv8`

un output semblable devrait s'afficher :

```
vagrant@site-altorf-dev:/vagrant/altorf$ npm run plv8

 altorf@1.0.0 plv8 /vagrant/altorf
 node node_modules/es6-to-plv8/cmd.js -n altorf -f python-lib/plv8/exportedFuncs.js -o python-lib/plv8/allPGFuncs -a -b ./.babelrc -e python-lib/plv8/funcDefs.json -d 'annotations -p 7772 -h 127.0.0.1 -U altprot'

 namespace: 'altorf',
  file: 'python-lib/plv8/exportedFuncs.js',
  outfile: 'python-lib/plv8/allPGFuncs',
  wrappers: '',
  definitions: 'python-lib/plv8/funcDefs.json',
  babelify: './.babelrc',
  watch: true,
  db: 'annotations -p 7772 -h 127.0.0.1 -U altprot' 
 Building PLV8 sql file...
Updating PostreSQL: psql -d annotations -p 7772 -h 127.0.0.1 -U altprot -f python-lib/plv8/allPGFuncs.sql
```