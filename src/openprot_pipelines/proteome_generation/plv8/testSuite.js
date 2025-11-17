
import expect from 'expect'

import {logTrace} from './plv8Helpers.js'


export const testCase = (title,func) => () => {

  let _dynTitle = null
  const dynTitleFunc = (t) => {
    _dynTitle = t
  }

  const titlez = () => _dynTitle || title

  try {
    func(dynTitleFunc)
    return {ok:true, title:titlez()}
  }
  catch(exception) {
    const t = titlez()
    return {ok:false, exception: t+"\n"+exception, title:t}
  }
}

export const testFunction_ = (funcName, func, funcArgs) =>
  testCase(
   `test ${funcName}(${JSON.stringify(funcArgs)})`,
    ()=>func(funcArgs)
  )

export const testFunction = (funcName, func, funcArgs, errorMsgTransform) => () => {

  const defaultTitle = `test ${funcName}(${JSON.stringify(funcArgs)})`

  const _errorMsgTransform = errorMsgTransform? errorMsgTransform : i=>i

  let _dynTitle = null
  const dynTitleFunc = (t) => {
    _dynTitle = t
  }

  const title = () => _dynTitle || defaultTitle

  try {
    func(funcArgs, dynTitleFunc)
    return {ok:true, title:title()}
  }
  catch(exception) {
    return {ok:false, exception: title() +"\n"+_errorMsgTransform(exception), title:title()}
  }
}



export const functionTestCase = (funcObject, funcName, funcArgs, expectValidator) => {

  if(!expectValidator) {
    expectValidator = i => i
  }

  const title = `select ${funcName}(${funcArgs.map(JSON.stringify).join(",")})`

  return () => {
    try {
      expectValidator(funcObject[funcName](...funcArgs))
      return {ok:true, title}
    }
    catch(exception) {
      return {ok:false, exception, title}
    }
  }
}

export const testSuite = testCases => () =>
  testCases
    .map(tc => tc())
    .map(tr => (
        tr.ok ?
          {title:tr.title, ok:true,  message:`${tr.title} passed.`} :
          {title:tr.title, ok:false, message: tr.exception}
      ))


const testResultType = `
  create type altorf_test_result as (title text, ok boolean, message text)
`
