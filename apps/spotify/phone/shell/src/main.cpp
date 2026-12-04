#include <QtGui/QApplication>
#include <QtDeclarative/QDeclarativeView>

#include "shell.h"

int main(int argc, char *argv[])
{
    QApplication app(argc, argv);

    QDeclarativeView view;
    view.setResizeMode(QDeclarativeView::SizeRootObjectToView);

    Shell shell(&view);
    shell.start();

    view.showFullScreen();
    return app.exec();
}
