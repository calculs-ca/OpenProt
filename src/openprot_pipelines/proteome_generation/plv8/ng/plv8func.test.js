

import plv8Func from './plv8func.macro.js'

import plv8Export from './plv8Export.macro.js'

import {testPLV8Func} from './test1.js'

export const zppppp = plv8Func(
  ['int','int', 'int'],
  (x1,x2) => {
    return 3129+x1+x2;
  }
)


export const testfn = plv8Export(
  zppppp,
  testPLV8Func
)