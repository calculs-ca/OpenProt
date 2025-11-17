
# Procédure de Release


Note: l'instance PROD et TEST sont sur le container:  openprot-api-prod-u22.vhost32



Remplacer <INSTANCE> par test, ou prod

```

ssh <username>@openprot-api-prod-u22.vhost32

<username>openprot-api-prod-u22:$ sudo -i
root@openprot-api-prod-u22:$ su openprot
openprot@openprot-api-prod-u22:$
openprot@openprot-api-prod-u22:$ cd /openprot-<INSTANCE>
openprot@openprot-api-prod-u22:$ git pull origin master
openprot@openprot-api-prod-u22:$ cd /openprot-<INSTANCE>/python-lib/openprot_pipeline/site
openprot@openprot-api-prod-u22:$ deno task lume
openprot@openprot-api-prod-u22:$ exit
root@openprot-api-prod-u22:$ systemctl restart openprot-api-<INSTANCE> 

```

Configs importantes: 

```
(openprot-venv-test) openprot@openprot-api-prod-u22:~$ ls -al /home/openprot
-rw-rw-r-- 1 openprot openprot  399 Jun 20 12:36 log-conf-prod.json
-rw-rw-r-- 1 openprot openprot  399 Jun 20 12:36 log-conf-test.json
-rw-rw-r-- 1 openprot openprot  150 Jun 20 14:36 openprot-api-prod.service.env
-rw-rw-r-- 1 openprot openprot  148 Jun 20 14:36 openprot-api-test.service.env
```

Services: 
```
ls -al /etc/systemd/system/openprot-api-* 
-rw-r--r-- 1 root root 402 Jun 20 12:32 /etc/systemd/system/openprot-api-prod.service
-rw-r--r-- 1 root root 401 Jun 20 14:02 /etc/systemd/system/openprot-api-test.service
```