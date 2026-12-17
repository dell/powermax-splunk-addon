import os
import tarfile
import shutil
import chardet
app_dir = "TA-DellEMC_VMAX"
archive_name = f"{app_dir}.tar.gz"

# Step 1: Remove all '__pycache__' directories and '*.pyc' files
for root, dirs, files in os.walk(app_dir):
    for d in dirs:
        if d == "__pycache__":
            shutil.rmtree(os.path.join(root, d))
            print(f"Removed __pycache__ directory: {os.path.join(root, d)}")
    for f in files:
        if f.endswith(".pyc"):
            os.remove(os.path.join(root, f))
            print(f"Removed .pyc file: {os.path.join(root, f)}")

# Step 1b: Remove specific files from PyU4V directory
files_to_remove = [
    ".gitignore",
    ".gitattributes",
    ".pylintrc",
    ".stestr.conf",
    ".readthedocs.yaml"
]
pyu4v_dir = os.path.join(app_dir, "bin", "py_lib_dir", "aob_py3", "PyU4V")
for filename in files_to_remove:
    file_path = os.path.join(pyu4v_dir, filename)
    if os.path.exists(file_path):
        os.remove(file_path)
        print(f"Removed file: {file_path}")

# Step 2: Set directory permissions to 755
for root, dirs, files in os.walk(app_dir):
    for d in dirs:
        os.chmod(os.path.join(root, d), 0o755)

# Step 3: Set file permissions to 644
for root, dirs, files in os.walk(app_dir):
    for f in files:
        file_path = os.path.join(root, f)
        os.chmod(file_path, 0o644)

# Step 4: Set executable permissions to 755 for files in 'bin/'
bin_dir = os.path.join(app_dir, "bin")
if os.path.exists(bin_dir):
    for f in os.listdir(bin_dir):
        file_path = os.path.join(bin_dir, f)
        if os.path.isfile(file_path):
            os.chmod(file_path, 0o755)

# Step 5: Convert specified files to UTF-8
files_to_convert = [
    os.path.join(app_dir, "appserver", "static", "js", "build", "globalConfig.json"),
    os.path.join(app_dir, "appserver", "static", "openapi.json"),
    os.path.join(app_dir, "bin", "py_lib_dir", "aob_py3", "PyU4V", "PyU4V", "tools", "openapi.json")
]

for file_path in files_to_convert:
    if os.path.exists(file_path):
        with open(file_path, 'rb') as f:
            raw_data = f.read()
            result = chardet.detect(raw_data)
            encoding = result['encoding']

        try:
            text = raw_data.decode(encoding)
            with open(file_path, 'w', encoding='utf-8') as f:
                f.write(text)
            print(f"Converted '{file_path}' from {encoding} to UTF-8.")
        except Exception as e:
            print(f"Failed to convert '{file_path}': {e}")
    else:
        print(f"File not found: {file_path}")
        

# Step 5b: Remove 'local' directory from within the app directory
local_dir = os.path.join(app_dir, "local")
if os.path.exists(local_dir) and os.path.isdir(local_dir):
    shutil.rmtree(local_dir)
    print(f"Removed 'local' directory: {local_dir}")
else:
    print(f"'local' directory not found at: {local_dir}")
    

# Step 5c: Remove 'local.meta' from metadata directory
local_meta_path = os.path.join(app_dir, "metadata", "local.meta")
if os.path.exists(local_meta_path):
    os.remove(local_meta_path)
    print(f"Removed 'local.meta' file: {local_meta_path}")
else:
    print(f"'local.meta' file not found at: {local_meta_path}")


# Step 6: Create a tar.gz archive of the cleaned app directory
with tarfile.open(archive_name, "w:gz") as tar:
    tar.add(app_dir, arcname=os.path.basename(app_dir))


print(f"App directory '{app_dir}' cleaned, converted, and packaged into '{archive_name}'.")