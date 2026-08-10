cmake_minimum_required(VERSION 3.16)
project(prismmanifest_gate LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

add_library(prismmanifest_gate
  src/canonicalize.cpp
  src/gate.cpp
  src/manifest_fb.cpp
)
target_include_directories(prismmanifest_gate PUBLIC include)

find_package(OpenSSL QUIET)
if(OpenSSL_FOUND)
  target_compile_definitions(prismmanifest_gate PUBLIC PRISMMANIFEST_HAVE_OPENSSL=1)
  target_link_libraries(prismmanifest_gate PUBLIC OpenSSL::Crypto)
  message(STATUS "PrismManifest: OpenSSL found — Ed25519 FlatBuffer gate enabled")
else()
  message(STATUS "PrismManifest: OpenSSL not found — canonicalize + quorum only")
endif()

add_executable(prismmanifest_canonicalize src/verify_main.cpp)
target_link_libraries(prismmanifest_canonicalize PRIVATE prismmanifest_gate)

add_executable(prismmanifest_gate_enforce src/gate_enforce_main.cpp)
target_link_libraries(prismmanifest_gate_enforce PRIVATE prismmanifest_gate)

# Shared library for in-process Python ctypes (no spawn).
add_library(prismmanifest_c SHARED src/c_api.cpp)
target_compile_definitions(prismmanifest_c PRIVATE PRISMMANIFEST_C_EXPORTS)
target_link_libraries(prismmanifest_c PRIVATE prismmanifest_gate)
# On Windows, consumers load prismmanifest_c.dll next to the Release binaries.
set_target_properties(prismmanifest_c PROPERTIES
  OUTPUT_NAME "prismmanifest_c"
  RUNTIME_OUTPUT_DIRECTORY_RELEASE "${CMAKE_BINARY_DIR}/Release"
  LIBRARY_OUTPUT_DIRECTORY_RELEASE "${CMAKE_BINARY_DIR}/Release"
)

enable_testing()
add_test(NAME canonicalize_450000 COMMAND prismmanifest_canonicalize "$450,000.00")
# FlatBuffer gate tests are driven from Python (tests/test_cpp_gate_enforce.py)
# which generates fixtures and invokes prismmanifest_gate_enforce when built.
