"""Constrain the decoder before exec, without a preexec_fn in the threaded worker."""
import os
import resource
import sys

resource.setrlimit(resource.RLIMIT_FSIZE, (60 * 1024**2,) * 2)
resource.setrlimit(resource.RLIMIT_AS, (1024**3,) * 2)
resource.setrlimit(resource.RLIMIT_CPU, (150, 155))
command = "/usr/bin/ffmpeg"
os.execv(command, [command, *sys.argv[1:]])
