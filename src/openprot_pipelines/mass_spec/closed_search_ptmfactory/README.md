modificationFactorty was generated with https://github.com/Labo-MAB/dmo_op/blob/main/workflow/scripts/ptmfactory_closedsearch.py

Put the resulting file path as '-ptm_configuration' argument for every relevant SearchGUI/PeptideShaker run.

Examples:

```bash
#generate id_params.par

java -Duser.home="$JAVA_USER_HOME" -Xmx27G -cp path/to/peptideshaker_jar eu.isas.peptideshaker.cmd.IdentificationParametersCLI -fixed_mods 'list, of, modifications' -variable_mods 'list, of, modifications' -out path/to/id_params -ptm_configuration path/to/modificationFactory

#run PeptideShaker
java -Duser.home="$JAVA_USER_HOME" -Xss1G -Xms16G -Xmx27G -cp path/to/peptideshaker_jar eu.isas.peptideshaker.cmd.PeptideShakerCLI -id_params path/to/id_params -ptm_configuration path/to/modificationFactory
```
