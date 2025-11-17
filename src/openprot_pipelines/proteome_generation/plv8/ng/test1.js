
import plv8Func from './plv8func.macro.js'
import {depz} from './dep.js'

export const testPLV8Func = plv8Func(
  ['int','text', 'text'],
  (x1,x2) => {
    return 130+x2+depz(x1)
  }
)
