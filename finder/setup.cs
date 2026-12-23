using System;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Windows.Forms;
using System.Diagnostics;

class Setup {
    [STAThread]
    static int Main(string[] args) {
        bool test = args.Length==2 && args[0]=="--verify";
        try {
            string root = test ? Path.GetFullPath(args[1]) : Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"Programs","LeadFinder");
            if (!test && MessageBox.Show("Install Lead Finder for this account?\n\n"+root+"\n\nClose Lead Finder before updating. Your database stays separate.","Lead Finder Setup",MessageBoxButtons.OKCancel)!=DialogResult.OK) return 0;
            Directory.CreateDirectory(root);
            string dest = Path.Combine(root,Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(dest);
            using (var stream=Assembly.GetExecutingAssembly().GetManifestResourceStream("payload"))
            using (var zip = new ZipArchive(stream,ZipArchiveMode.Read)) zip.ExtractToDirectory(dest);
            string exe=Path.Combine(dest,"LeadFinder.exe");
            if (!File.Exists(exe)) throw new Exception("Missing application");
            if (test) return 0;
            dynamic shell=Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
            dynamic shortcut=shell.CreateShortcut(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory),"Lead Finder.lnk"));
            shortcut.TargetPath=exe;
            shortcut.WorkingDirectory=dest;
            shortcut.Save();
            if(MessageBox.Show("Installation complete. A shortcut is on your desktop.\nOpen Lead Finder now?","Lead Finder",MessageBoxButtons.YesNo)==DialogResult.Yes)Process.Start(exe);
            return 0;
        } catch(Exception e) {if(!test)MessageBox.Show(e.Message,"Setup error");return 1;}
    }
}
