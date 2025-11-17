
const t = require("babel-types")


const {createMacro} = require('babel-plugin-macros')

const plv8BaseTypes = [
  "oid",
  "bool",
  "int2",
  "int4",
  "int8",
  "float4",
  "float8",
  "numeric",
  "text",
  "date",
  "timestamp",
  "timestamptz",
  "bytea",
  "json",
  "jsonb"
]

const allPLV8Types = plv8BaseTypes

const createExportedConstVar = (name, assignedExpression) =>
  t.exportNamedDeclaration(
    t.variableDeclaration(
      'const',
      [t.variableDeclarator(t.identifier(name),assignedExpression)]
    ),
    [t.exportSpecifier(t.identifier(name),t.identifier(name))]
  )

const genFuncSignature = (paramTypes, paramNames, funcName) => {
  const a = []
  for(let i = 0; i < paramNames.length; i++) {
    a.push(t.objectExpression([
      t.objectProperty(t.stringLiteral("n"), t.stringLiteral(paramNames[i])),
      t.objectProperty(t.stringLiteral("t"), t.stringLiteral(paramTypes[i]))
    ]))
  }
  return t.objectExpression([
    t.objectProperty(t.stringLiteral("f"), t.identifier(funcName)),
    t.objectProperty(t.stringLiteral("args"), t.arrayExpression(a)),
    t.objectProperty(t.stringLiteral("r"), t.stringLiteral(paramTypes[paramTypes.length-1]))
  ])
}


function plv8Func({references, state, babel}) {

  references.default.forEach(r => {

    const varName = r.parentPath.container.id.name
    const paramTypesNode = r.parentPath.node.arguments[0]
    const funcDeclaration = r.parentPath.node.arguments[1]


    const exportDecl = r.parentPath.findParent((path) => {
      return path.type == 'ExportNamedDeclaration'
    });

    if(!exportDecl) {
      throw `${varName} must have an export declaration`
    }

    if(paramTypesNode.type != "ArrayExpression") {
      throw `first arg of ${name} should be an array of strings`
    }

    const paramTypes = paramTypesNode.elements.map(e => {
      if(e.type != "StringLiteral") {
        throw `first arg of ${name} has an elelemt of type ${e.type}, should be an array of strings`
      }

      //TODO: validate types
      return e.value
    })

    const paramNames = funcDeclaration.params.map(p => p.name)

    if(paramNames.length != (paramTypesNode.elements.length - 1)) {
      const msg = `function ${name} has ${paramNames.length} args types while declaring ${paramTypesNode.elements.length -1} input args`
      throw msg
    }

    exportDecl.replaceWithMultiple([
      createExportedConstVar(
        varName,
        funcDeclaration
      ),
      createExportedConstVar(
        "__"+varName+"__",
          genFuncSignature(paramTypes, paramNames, varName)
      )
    ])
  })
}


module.exports = createMacro(plv8Func)