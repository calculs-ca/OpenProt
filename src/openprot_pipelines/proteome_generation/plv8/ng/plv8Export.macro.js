const t = require("babel-types")

const {createMacro} = require('babel-plugin-macros')


function plv8Export({references, state, babel}) {
  references.default.forEach(r => {
    r.parentPath.replaceWith(t.arrayExpression(
      r.parentPath.node.arguments.map(a => t.identifier("__"+a.loc.identifierName+"__"))
    ))
  })
}


module.exports = createMacro(plv8Export)