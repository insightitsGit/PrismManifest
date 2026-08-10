/**
 * Binary Group 3 entrypoint: decode ParameterManifest FlatBuffer, verify Ed25519,
 * enforce gate status. No DAG compute runs on REJECT / REFUSE / pending human.
 *
 * Usage:
 *   prismmanifest_gate_enforce <manifest.fbs> <public.pem> [expected_key_id] [expected_dag_id]
 *
 * Exit codes: 0 ACCEPT, 2 ACCEPT_PENDING_HUMAN, 1 REJECT / error.
 */
#include "prismmanifest/manifest.hpp"

#include <fstream>
#include <iostream>
#include <iterator>
#include <stdexcept>
#include <string>
#include <vector>

static std::vector<uint8_t> read_file(const std::string& path) {
  std::ifstream in(path, std::ios::binary);
  if (!in) {
    throw std::runtime_error("cannot open: " + path);
  }
  return std::vector<uint8_t>(std::istreambuf_iterator<char>(in), {});
}

static std::string read_text(const std::string& path) {
  std::ifstream in(path);
  if (!in) {
    throw std::runtime_error("cannot open: " + path);
  }
  return std::string(std::istreambuf_iterator<char>(in), {});
}

int main(int argc, char** argv) {
  if (argc < 3) {
    std::cerr << "usage: prismmanifest_gate_enforce <manifest.fbs> <public.pem> "
                 "[expected_key_id] [expected_dag_id]\n";
    return 1;
  }
  try {
    auto fb = read_file(argv[1]);
    auto pem = read_text(argv[2]);
    std::string key_id = argc > 3 ? argv[3] : "";
    std::string dag_id = argc > 4 ? argv[4] : "";
    auto result = prismmanifest::enforce_group3_boundary_flatbuffer(
        fb.data(), fb.size(), pem, key_id, dag_id, "", false);
    std::cout << result.message << "\n";
    if (result.decision == prismmanifest::GateDecision::ACCEPT) {
      // Placeholder: DAG compute would run only after ACCEPT.
      return 0;
    }
    if (result.decision == prismmanifest::GateDecision::ACCEPT_PENDING_HUMAN) {
      return 2;
    }
    return 1;
  } catch (const std::exception& exc) {
    std::cerr << "error: " << exc.what() << "\n";
    return 1;
  }
}
