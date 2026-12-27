/* OpenTeX.app's program on macOS, where Nix builds it.
 *
 * macOS takes a program's name, icon, and version (in crash reports, say) from the app that its file is in. A
 * script that starts Python is not enough: from then on, the program is Python. So this one is in the app and runs
 * Python by itself.
 *
 * Without a script to run, it was opened as an app: the command `opentex` sets up everything that OpenTeX needs, and
 * then runs its own script with this program (its first line says so).
 *
 * It holds no path of this very version. Otherwise it would be a different program after each update, and macOS would
 * ask again whether it may use what OpenTeX keeps in the keychain. */

#include <Python.h>
#include <mach-o/dyld.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#define SCRIPT "-wrapped"

static int is_script(const char *path) {
  size_t n = strlen(path), m = strlen(SCRIPT);
  return n > m && path[0] == '/' && strcmp(path + n - m, SCRIPT) == 0;
}

/* …/Applications/OpenTeX.app/Contents/MacOS/OpenTeX → …/bin/opentex */
static int open_app(char **argv) {
  char here[4096], real[PATH_MAX];
  uint32_t size = sizeof here;
  if (_NSGetExecutablePath(here, &size) != 0 || !realpath(here, real)) return 1;
  for (int i = 0; i < 5; i++) {
    char *cut = strrchr(real, '/');
    if (!cut) return 1;
    *cut = 0;
  }
  if (strlcat(real, "/bin/opentex", sizeof real) >= sizeof real) return 1;
  argv[0] = real;
  execv(real, argv);
  perror(real);
  return 1;
}

int main(int argc, char **argv) {
  if (argc < 2 || !is_script(argv[1])) return open_app(argv);
  PyConfig config;
  PyConfig_InitPythonConfig(&config);
  PyStatus status = PyConfig_SetBytesString(&config, &config.executable, PYTHON); /* where its library is, too */
  if (!PyStatus_Exception(status)) status = PyConfig_SetBytesArgv(&config, argc, argv);
  if (!PyStatus_Exception(status)) status = Py_InitializeFromConfig(&config);
  PyConfig_Clear(&config);
  if (PyStatus_Exception(status)) Py_ExitStatusException(status);
  return Py_RunMain();
}
