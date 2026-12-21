
# Pour lancer le site sur un poste de développement 

## install Deno

  https://docs.deno.com/runtime/getting_started/installation/
  

## run dev server with rest backend set to prod api
```
  cd site
  deno task serve-prod-api 
```

## run dev server with rest backend set to test api
```
  cd site
  deno task serve-test-api 
```

# Pour mettre à jour le site


```

sudo -i 
su openprot 
cd /openprot-prod/
git pull origin prod

cd site 
deno task build
exit 

systemctl restart openprpot-api-prod
```

Note: pour l'environement test, remplacer : 

+ /openprot-prod/ -> /openprot-test/
+ git pull origin prod -> git pull origin test
+ systemctl restart openprpot-api-prod -> systemctl restart openprpot-api-test