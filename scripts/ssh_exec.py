"""Utility: execute commands on remote server via SSH with password auth."""
import sys, paramiko, os

HOST = "188.225.42.68"
USER = "root"
PASSWORD = os.environ.get("VPS_PASSWORD", "")

def run(cmd: str, timeout: int = 120) -> tuple[int, str]:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username=USER, password=PASSWORD, timeout=15)
    stdin, stdout, stderr = client.exec_command(cmd, timeout=timeout)
    out = stdout.read().decode()
    err = stderr.read().decode()
    rc = stdout.channel.recv_exit_status()
    client.close()
    return rc, (out + err).strip()

def upload_file(local_path: str, remote_path: str):
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username=USER, password=PASSWORD, timeout=15)
    sftp = client.open_sftp()
    sftp.put(local_path, remote_path)
    sftp.close()
    client.close()

if __name__ == "__main__":
    cmd = " && ".join(sys.argv[1:]) if len(sys.argv) > 1 else "echo CONNECTED && hostname && uname -a"
    rc, out = run(cmd)
    print(out)
    sys.exit(rc)
