# Every entry point that builds an app's QGuiApplication must drop the inherited layer-shell integration first.
foreach(f ${FILES})
  file(READ "${f}" txt)
  string(FIND "${txt}" "dropInheritedShellIntegration" p_drop)
  string(FIND "${txt}" "QGuiApplication app(" p_app)
  if(p_drop EQUAL -1 OR p_app EQUAL -1 OR p_drop GREATER p_app)
    message(FATAL_ERROR "${f}: dropInheritedShellIntegration() must be called before QGuiApplication is constructed")
  endif()
endforeach()
