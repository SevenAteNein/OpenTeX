/* OpenTeX.app's program on macOS, where Nix builds it.
 *
 * macOS takes a program's name, icon, and version (in crash reports, say) from the app that its file is in. A
 * script that starts Python is not enough: from then on, the program is Python. So this one is in the app and runs
 * Python by itself.
 *
 * Without a script to run, it was opened as an app: the command `opentex` sets up everything that OpenTeX needs, and
 * then runs its own script with this program (its first line says so).
 *
 * nix-darwin copies the app to /Applications/Nix Apps, so where the command is cannot be told from where the app is.
 * It is in the app, in Resources/command, and not in here: otherwise this would be a different program after each
 * update, and macOS would ask again whether it may use what OpenTeX keeps in the keychain. */

#include <Python.h>
#include <mach-o/dyld.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#define SCRIPT "-wrapped"

static int is_script(const char *path) {
  size_t n = strlen(path), m = strlen(SCRIPT);
  return n > m && path[0] == '/' && strcmp(path + n - m, SCRIPT) == 0;
}

/* Contents/MacOS/OpenTeX → the command in Contents/Resources/command */
static int open_app(char **argv) {
  char here[4096], path[PATH_MAX], command[PATH_MAX];
  uint32_t size = sizeof here;
  if (_NSGetExecutablePath(here, &size) != 0 || !realpath(here, path)) return 1;
  for (int i = 0; i < 2; i++) {
    char *cut = strrchr(path, '/');
    if (!cut) return 1;
    *cut = 0;
  }
  if (strlcat(path, "/Resources/command", sizeof path) >= sizeof path) return 1;
  FILE *file = fopen(path, "r");
  if (!file || !fgets(command, sizeof command, file)) {
    perror(path);
    return 1;
  }
  fclose(file);
  command[strcspn(command, "\n")] = 0;
  argv[0] = command;
  execv(command, argv);
  perror(command);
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
