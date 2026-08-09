cmake_minimum_required(VERSION 3.16)
project(paramgate_gate LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

add_library(paramgate_gate
  src/canonicalize.cpp
  src/gate.cpp
  src/manifest_fb.cpp
)
target_include_directories(paramgate_gate PUBLIC include)

find_package(OpenSSL QUIET)
if(OpenSSL_FOUND)
  target_compile_definitions(paramgate_gate PUBLIC PARAMGATE_HAVE_OPENSSL=1)
  target_link_libraries(paramgate_gate PUBLIC OpenSSL::Crypto)
  message(STATUS "ParamGate: OpenSSL found — Ed25519 FlatBuffer gate enabled")
else()
  message(STATUS "ParamGate: OpenSSL not found — canonicalize + quorum only")
endif()

add_executable(paramgate_canonicalize src/verify_main.cpp)
target_link_libraries(paramgate_canonicalize PRIVATE paramgate_gate)

add_executable(paramgate_gate_enforce src/gate_enforce_main.cpp)
target_link_libraries(paramgate_gate_enforce PRIVATE paramgate_gate)

# Shared library for in-process Python ctypes (no spawn).
add_library(paramgate_c SHARED src/c_api.cpp)
target_compile_definitions(paramgate_c PRIVATE PARAMGATE_C_EXPORTS)
target_link_libraries(paramgate_c PRIVATE paramgate_gate)
# On Windows, consumers load paramgate_c.dll next to the Release binaries.
set_target_properties(paramgate_c PROPERTIES
  OUTPUT_NAME "paramgate_c"
  RUNTIME_OUTPUT_DIRECTORY_RELEASE "${CMAKE_BINARY_DIR}/Release"
  LIBRARY_OUTPUT_DIRECTORY_RELEASE "${CMAKE_BINARY_DIR}/Release"
)

enable_testing()
add_test(NAME canonicalize_450000 COMMAND paramgate_canonicalize "$450,000.00")
# FlatBuffer gate tests are driven from Python (tests/test_cpp_gate_enforce.py)
# which generates fixtures and invokes paramgate_gate_enforce when built.
